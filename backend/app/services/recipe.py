"""推荐服务（确定性召回 + 排序，LLM 只做理由表达）"""
import json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Recipe, RecipeFeedback, RecipeIngredient
from app.schemas.recipe import NutritionInfo, RecipeBrief, RecommendRequest
from app.services import config_store, embedding
from app.services.hard_filter import fetch_candidates, second_check
from app.services.nutrition import calc_nutrition


def recipe_nutrition(recipe: Recipe) -> dict:
    """按菜谱食材计算每份营养"""
    nutrition_db = {
        ri.ingredient.name: {
            "kcal": ri.ingredient.kcal,
            "protein": ri.ingredient.protein,
            "fat": ri.ingredient.fat,
            "carbs": ri.ingredient.carbs,
            "fiber": ri.ingredient.fiber,
            "sodium": ri.ingredient.sodium,
            "vitamin_a": ri.ingredient.vitamin_a,
            "vitamin_b1": ri.ingredient.vitamin_b1,
            "vitamin_b2": ri.ingredient.vitamin_b2,
            "vitamin_c": ri.ingredient.vitamin_c,
            "vitamin_e": ri.ingredient.vitamin_e,
            "calcium": ri.ingredient.calcium,
            "iron": ri.ingredient.iron,
            "zinc": ri.ingredient.zinc,
            "selenium": ri.ingredient.selenium,
            "potassium": ri.ingredient.potassium,
            "edible_rate": ri.ingredient.edible_rate,
        }
        for ri in recipe.ingredients
    }
    ingredients = [
        {"name": ri.ingredient.name, "amount": ri.amount, "unit": ri.unit}
        for ri in recipe.ingredients
    ]
    return calc_nutrition(ingredients, recipe.servings, nutrition_db)


def recipe_to_brief(recipe: Recipe, nutrition: dict | None = None) -> RecipeBrief:
    """ORM 菜谱 → 列表用简要模型"""
    return RecipeBrief(
        id=recipe.id,
        name=recipe.name,
        category=recipe.category,
        cuisine=recipe.cuisine,
        tags=json.loads(recipe.tags or "[]"),
        minutes=recipe.minutes,
        difficulty=recipe.difficulty,
        servings=recipe.servings,
        image_url=recipe.image_url,
        description=recipe.description,
        nutrition=NutritionInfo(**nutrition) if nutrition else None,
    )


def _is_meat_ingredient(name: str) -> bool:
    """牛奶、鸡蛋这类含关键字但不是肉的食材要排除。"""
    if any(x in name for x in ("牛奶", "牛油", "鸡蛋", "鸭蛋", "鱼豆腐", "鱼露")):
        return False
    return any(k in name for k in ("肉", "鱼", "虾", "鸭", "牛", "羊", "猪", "排骨", "鸡胸", "鸡腿", "鸡翅"))


# 条件字段 → 每份营养字段，用于硬过滤与排序加分。
NUTRIENT_CONDITIONS = {
    "fiber_min": "fiber",
    "vitamin_c_min": "vitamin_c",
    "vitamin_a_min": "vitamin_a",
    "calcium_min": "calcium",
    "iron_min": "iron",
}


def _tag_route(
    recipes: list[Recipe],
    requirement: dict,
    tags: dict | None = None,
    nutrition_map: dict[int, dict] | None = None,
) -> list[int]:
    """标签/规则召回：按口味、菜系、分类、已有食材重叠度打分"""
    taste = requirement.get("taste")
    cuisine = requirement.get("cuisine")
    category = requirement.get("category")
    preferred_cuisine = (tags or {}).get("cuisine") or ""
    have = set(requirement.get("ingredients_have") or [])

    scored = []
    for recipe in recipes:
        score = 0.0
        recipe_tags = json.loads(recipe.tags or "[]")
        if taste and taste in recipe_tags:
            score += 3.0
        if cuisine and recipe.cuisine == cuisine:
            score += 2.0
        # 档案里的菜系偏好只做加分，不淘汰其他菜系
        if preferred_cuisine and recipe.cuisine == preferred_cuisine:
            score += 1.5
        if category and recipe.category == category:
            score += 2.0
        if have:
            names = {ri.ingredient.name for ri in recipe.ingredients}
            score += len(names & have) * 1.5
        if requirement.get("protein_min"):
            # 有肉/鱼虾的菜优先；鸡蛋算蛋类蛋白，不能当成“肉”。
            if any(_is_meat_ingredient(ri.ingredient.name) for ri in recipe.ingredients):
                score += 4.0
        # 维生素/矿物质：超过下限越多分越高，最多加 4 分。
        for cond_key, nutrient in NUTRIENT_CONDITIONS.items():
            limit = requirement.get(cond_key)
            if not limit:
                continue
            value = (nutrition_map or {}).get(recipe.id, {}).get(nutrient)
            if value is not None:
                score += min(4.0, float(value) / float(limit) * 2.0)
        score += max(0.0, (60 - recipe.minutes) / 60.0)
        scored.append((recipe.id, score))

    scored.sort(key=lambda x: x[1], reverse=True)
    return [rid for rid, _ in scored]


def _rrf(*routes: list[int], k: int = 60) -> dict[int, float]:
    fused: dict[int, float] = {}
    for route in routes:
        for rank, rid in enumerate(route, start=1):
            fused[rid] = fused.get(rid, 0.0) + 1.0 / (k + rank)
    return fused


async def search_scored(
    db: AsyncSession,
    requirement: dict,
    tags: dict | None = None,
    top_k: int | None = None,
    user_id: str = "local",
) -> list[dict]:
    """
    多路召回 + 确定性排序（任务书 U-07 / W1 第 5~6 步）

    路线：硬约束过滤 → 标签召回 + 语义召回 → RRF 融合 → 加权打分
    返回每项 {recipe, score, score_parts, route_hits}
    """
    tags = tags or {}
    top_k = top_k or config_store.get_int("retrieve_top_k")

    # 营养诉求：先按食材克数算出每份营养，再做确定性硬过滤，避免只按口味召回素菜。
    nutrient_limits = {
        key: requirement[key] for key in NUTRIENT_CONDITIONS if requirement.get(key)
    }

    async def _filtered_candidates(taste, category, cuisine):
        """安全过滤（过敏原/忌口/素食/炊具）始终生效，口味类条件由调用方决定是否放宽。"""
        items = await fetch_candidates(
            db,
            allergen_codes=tags.get("allergen_codes"),
            dislikes=tags.get("dislikes"),
            diet_type=tags.get("diet_type") or "normal",
            max_minutes=requirement.get("max_minutes"),
            category=category,
            cuisine=cuisine,
            taste=taste,
            exclude=requirement.get("exclude"),
            cookware=tags.get("cookware"),
        )
        if not items:
            return [], {}
        nutrition_map: dict[int, dict] = {}
        if requirement.get("protein_min") or nutrient_limits:
            nutrition_map = {recipe.id: recipe_nutrition(recipe) for recipe in items}
        protein_min = requirement.get("protein_min")
        if protein_min:
            items = [
                recipe for recipe in items
                if (nutrition_map.get(recipe.id, {}).get("protein") or 0) >= float(protein_min)
            ]
        if requirement.get("meat_only"):
            items = [
                recipe for recipe in items
                if any(_is_meat_ingredient(ri.ingredient.name) for ri in recipe.ingredients)
            ]
        for cond_key, nutrient in NUTRIENT_CONDITIONS.items():
            limit = nutrient_limits.get(cond_key)
            if not limit:
                continue
            items = [
                recipe for recipe in items
                if (nutrition_map.get(recipe.id, {}).get(nutrient) or 0) >= float(limit)
            ]
        return items, nutrition_map

    candidates, nutrition_map = await _filtered_candidates(
        requirement.get("taste"), requirement.get("category"), requirement.get("cuisine")
    )

    # 用户明确说“手上有这些食材”时，候选必须至少用到其中一种（名称或别名），
    # 否则等于没听进去。旧的口味/分类/菜系条件与食材冲突时优先食材——
    # 那是用户最新说的；过敏原/忌口/素食等安全过滤在任何分支都不放宽。
    have = set(requirement.get("ingredients_have") or [])
    if have:
        def uses_have(recipe: Recipe) -> bool:
            tokens = set()
            for ri in recipe.ingredients:
                tokens.add(ri.ingredient.name)
                tokens.update(json.loads(ri.ingredient.aliases or "[]"))
            return bool(tokens & have)

        matched = [recipe for recipe in candidates if uses_have(recipe)]
        if not matched:
            relaxed, relaxed_map = await _filtered_candidates(None, None, None)
            matched = [recipe for recipe in relaxed if uses_have(recipe)]
            if matched:
                nutrition_map = {**nutrition_map, **relaxed_map}
                # 条件确实被放宽了，同步从需求里去掉（调用方持有同一 dict），
                # 避免回复摘要还声称「清淡/家常菜」，后续打分也不再按这些条件加权。
                for key in ("taste", "category", "cuisine"):
                    requirement.pop(key, None)
        if matched:
            candidates = matched

    # 早餐场景：只推适合早餐的菜（早餐标签 / 主食 / 粥）。
    # 旧的「汤羹」等分类条件与早餐互斥时优先餐次，放宽分类/菜系再试；
    # 都没有合适的才退回常规推荐，不能照旧端出午晚餐菜。
    if requirement.get("meal_type") == "breakfast":
        def breakfast_suitable(recipe: Recipe) -> bool:
            recipe_tags = json.loads(recipe.tags or "[]")
            return "早餐" in recipe_tags or "粥" in recipe_tags or recipe.category == "主食"

        breakfast = [recipe for recipe in candidates if breakfast_suitable(recipe)]
        if not breakfast:
            relaxed, relaxed_map = await _filtered_candidates(requirement.get("taste"), None, None)
            breakfast = [recipe for recipe in relaxed if breakfast_suitable(recipe)]
            if breakfast:
                nutrition_map = {**nutrition_map, **relaxed_map}
                for key in ("category", "cuisine"):
                    requirement.pop(key, None)
        if breakfast:
            candidates = breakfast
    if not candidates:
        return []

    tag_rank = _tag_route(candidates, requirement, tags, nutrition_map)

    docs = {recipe.id: embedding.document_for(recipe) for recipe in candidates}
    semantic_rank = await embedding.rank_by_similarity(
        db, requirement.get("query") or _requirement_text(requirement), docs,
    )

    routes = [tag_rank]
    if semantic_rank:
        routes.append(semantic_rank)
    fused = _rrf(*routes, k=config_store.get_int("rrf_k"))

    feedback = await _feedback_map(db, user_id)

    w_taste = config_store.get_float("w_taste")
    w_time = config_store.get_float("w_time")
    w_feedback = config_store.get_float("w_feedback")
    max_minutes = requirement.get("max_minutes") or 90

    results = []
    for recipe in candidates:
        base = fused.get(recipe.id, 0.0)
        recipe_tags = json.loads(recipe.tags or "[]")
        taste_part = 1.0 if requirement.get("taste") and requirement["taste"] in recipe_tags else 0.0
        time_part = max(0.0, 1 - recipe.minutes / max_minutes)
        feedback_part = feedback.get(recipe.id, 0.0)

        score_parts = {
            "recall": round(base, 5),
            "taste": round(taste_part, 3),
            "time": round(time_part, 3),
            "feedback": round(feedback_part, 3),
            "nutrition": 0.0,  # 第 7 步计算营养后再补
        }
        score = (
            base * 100
            + w_taste * taste_part
            + w_time * time_part
            + w_feedback * feedback_part
        )
        results.append(
            {
                "recipe": recipe,
                "score": round(score, 3),
                "score_parts": score_parts,
                "route_hits": {
                    "tag": recipe.id in tag_rank,
                    "semantic": bool(semantic_rank) and recipe.id in semantic_rank,
                },
            }
        )

    results.sort(key=lambda x: (x["score"], x["score_parts"]["time"]), reverse=True)
    return results[:top_k]


def _requirement_text(requirement: dict) -> str:
    parts = []
    for key, label in (
        ("taste", "口味"),
        ("cuisine", "菜系"),
        ("category", "分类"),
        ("max_minutes", "时长"),
        ("ingredients_have", "已有食材"),
        ("exclude", "忌口"),
    ):
        value = requirement.get(key)
        if value:
            parts.append(f"{label}{value}")
    return " ".join(parts) or "家常菜"


async def _feedback_map(db: AsyncSession, user_id: str = "local") -> dict[int, float]:
    """历史反馈 → 排序加成；冷启动时为空，用默认权重"""
    rows = (
        await db.execute(select(RecipeFeedback).where(RecipeFeedback.user_id == user_id))
    ).scalars().all()
    result: dict[int, float] = {}
    for row in rows:
        value = 0.0
        if row.favorite:
            value += 1.0
        if row.cooked:
            value += 0.5
        if row.rating:
            value += (row.rating - 3) / 2.0
        if row.disliked:
            value -= 2.0
        result[row.recipe_id] = max(-2.0, min(2.0, value))
    return result


async def recommend_recipes(
    req: RecommendRequest,
    db: AsyncSession,
    tags: dict | None = None,
    targets: dict | None = None,
    user_id: str = "local",
) -> list[Recipe]:
    """兼容旧接口：返回排序后的菜谱对象

    与对话推荐一致：拿到候选后按营养目标贴合度加权重排（U-07）。
    """
    requirement = req.model_dump()
    exclude_ids = set(req.exclude_ids or [])
    # 「换一批」：多召回与排除数量相同的候选，过滤掉已展示的，仍补足 top_k
    ranked = await search_scored(
        db, requirement, tags, top_k=req.top_k + len(exclude_ids), user_id=user_id
    )
    if exclude_ids:
        ranked = [r for r in ranked if r["recipe"].id not in exclude_ids]
    if tags:
        ranked = [r for r in ranked if not second_check(r["recipe"], tags)]

    if targets and not targets.get("restricted"):
        from app.services.targets import nutrition_fit

        limit = min(len(ranked), config_store.get_int("nutrition_top_n"))
        weight = config_store.get_float("w_nutrition")
        for item in ranked[:limit]:
            nutrition = recipe_nutrition(item["recipe"])
            fit = nutrition_fit(nutrition, targets) if nutrition.get("coverage", 0) >= config_store.get_float("coverage_threshold") else None
            item["score_parts"]["nutrition"] = fit if fit is not None else 0.0
            item["score"] = round(item["score"] + (fit or 0) * weight * 100, 3)
        ranked.sort(key=lambda x: x["score"], reverse=True)

    return [r["recipe"] for r in ranked[: req.top_k]]
