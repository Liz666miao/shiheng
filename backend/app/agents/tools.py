"""工具层（任务书 4.4 工具清单 T-01 ~ T-16）

统一封装：注册表、受控调用、权限注入（user_id 与档案约束不进模型参数）、
异常转结构化错误（不把异常抛给模型）。
"""
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.logger import logger
from app.db.database import AsyncSessionLocal
from app.db.models import Recipe, RecipeIngredient
from app.schemas.agent import AgentRequirement
from app.services import diary, matcher, normalize, safety, verify
from app.services.hard_filter import second_check
from app.services.nutrition import calc_nutrition
from app.services.profile import compute_targets, get_profile, profile_tags
from app.services.recipe import recipe_nutrition, recipe_to_brief, search_scored
from app.services.targets import compare_with_targets


async def load_recipe(db: AsyncSession, recipe_id: int) -> Recipe | None:
    return (
        await db.execute(
            select(Recipe)
            .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
            .where(Recipe.id == recipe_id)
        )
    ).scalar_one_or_none()


def recipe_card(recipe: Recipe, nutrition: dict | None = None, extra: dict | None = None) -> dict:
    brief = recipe_to_brief(recipe, nutrition).model_dump()
    if extra:
        brief.update(extra)
    return brief


# ---------------------------------------------------------------- 读工具

async def t01_profile_tags(user_id: str = "local") -> dict:
    """T-01 脱敏标签与目标"""
    async with AsyncSessionLocal() as db:
        profile = await get_profile(db, user_id)
        return {"tags": profile_tags(profile), "targets": compute_targets(profile)}


async def t03_search_recipes(
    requirement: dict, user_id: str = "local", top_k: int = 8
) -> dict:
    """T-03 召回与排序（过敏原/忌口取自服务端档案，不接受模型传入）"""
    async with AsyncSessionLocal() as db:
        profile = await get_profile(db, user_id)
        tags = profile_tags(profile)
        ranked = await search_scored(db, requirement, tags, top_k=top_k, user_id=user_id)

        items = []
        for item in ranked:
            recipe = item["recipe"]
            problems = second_check(recipe, tags)  # 输出前二次校验
            if problems:
                logger.warning(f"二次校验剔除 {recipe.name}: {problems}")
                continue
            items.append(
                {
                    "recipe_id": recipe.id,
                    "name": recipe.name,
                    "tags": recipe_to_brief(recipe).tags,
                    "minutes": recipe.minutes,
                    "difficulty": recipe.difficulty,
                    "category": recipe.category,
                    "cuisine": recipe.cuisine,
                    "score": item["score"],
                    "score_parts": item["score_parts"],
                    "route_hits": item["route_hits"],
                }
            )
        return {"items": items, "count": len(items)}


async def t04_match_by_ingredients(
    items: list[dict], user_id: str = "local", assume_staples: bool = True, top_k: int = 8
) -> dict:
    """T-04 按食材覆盖度匹配，返回 have / missing / coverage"""
    async with AsyncSessionLocal() as db:
        profile = await get_profile(db, user_id)
        tags = profile_tags(profile)
        result = await matcher.match_by_ingredients(
            db, items, tags, assume_staples=assume_staples, top_k=top_k
        )
        return {
            "items": result["items"],
            "unresolved": result["unresolved"],
            "matches": [
                {
                    "recipe_id": m["recipe"].id,
                    "name": m["recipe"].name,
                    "minutes": m["recipe"].minutes,
                    "have": m["have"],
                    "missing": m["missing"],
                    "core_missing": m["core_missing"],
                    "coverage": m["coverage"],
                    "substitutes": m["substitutes"],
                }
                for m in result["matches"]
            ],
            "total": result["total"],
        }


async def t05_normalize_ingredients(raw_items: list[dict]) -> dict:
    """T-05 别名匹配 + 克重换算；无法确定不猜"""
    async with AsyncSessionLocal() as db:
        index, _ = await normalize.build_food_index(db)
        items = normalize.normalize_items(raw_items, index)
        return {
            "items": items,
            "unresolved": normalize.unresolved_items(items),
            "assumed": normalize.assumed_items(items),
        }


def t06_calc_recipe_nutrition(recipe: Recipe, servings: float | None = None) -> dict:
    """T-06 确定性计算每份营养"""
    nutrition = recipe_nutrition(recipe)
    if servings is not None:
        factor = servings
        for key in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
            if nutrition.get(key) is not None:
                nutrition[key] = round(nutrition[key] * factor, 1)
    return nutrition


def t07_calc_meal_nutrition(entries: list[dict]) -> dict:
    """T-07 汇总一餐/一日"""
    return calc_meal_nutrition_safe(entries)


def calc_meal_nutrition_safe(entries: list[dict]) -> dict:
    totals: dict[str, float | None] = {}
    for key in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
        values = [e[key] for e in entries if isinstance(e.get(key), (int, float))]
        totals[key] = round(sum(values), 1) if values else None
    coverages = [e.get("coverage", 0) for e in entries if e.get("coverage") is not None]
    totals["coverage"] = round(sum(coverages) / len(coverages), 3) if coverages else 0.0
    return totals


def t08_compare_with_targets(nutrition: dict, targets: dict) -> dict:
    return compare_with_targets(nutrition, targets)


async def t09_get_diary(start: str, end: str, user_id: str = "local") -> dict:
    """T-09 取饮食日志汇总（仅限本人）"""
    async with AsyncSessionLocal() as db:
        entries = await diary.list_logs(db, start, end, user_id)
        profile = await get_profile(db, user_id)
        targets = compute_targets(profile)
        totals = calc_meal_nutrition_safe([e["nutrition"] for e in entries])
        return {
            "entries": entries,
            "totals": totals,
            "compare": compare_with_targets(totals, targets),
            "targets": targets,
        }


async def t10_log_meal(
    entries: list[dict],
    log_date: str,
    meal_type: str,
    idem_key: str,
    user_id: str = "local",
) -> dict:
    """T-10 写饮食日志（HC-3 确认后执行，幂等）"""
    written = []
    async with AsyncSessionLocal() as db:
        for idx, entry in enumerate(entries):
            key = f"{idem_key}:{idx}"
            recipe_id = entry.get("recipe_id")
            grams = entry.get("grams")
            nutrition = None

            if recipe_id:
                recipe = await load_recipe(db, recipe_id)
                if recipe is None:
                    continue
            elif entry.get("food_name") and grams:
                nutrition = await diary.quick_nutrition_for_food(
                    db, entry["food_name"], float(grams)
                )

            log = await diary.add_log(
                db,
                log_date=log_date,
                meal_type=meal_type,
                recipe_id=recipe_id,
                food_name=entry.get("food_name", ""),
                grams=grams,
                servings=float(entry.get("servings") or 1),
                nutrition=nutrition or None,
                idem_key=key,
                user_id=user_id,
            )
            written.append({"id": log.id, "recipe_id": recipe_id or None})
        await db.commit()
    return {"written": written, "count": len(written)}


# ---------------------------------------------------------------- 校验与健康

def t11_verify_numbers(text: str, tool_values: list[float]) -> dict:
    return verify.verify_numbers(text, tool_values)


def t13_health_check(tags: dict, nutrition: dict | None = None, text: str = "") -> dict:
    flags = safety.health_flags(nutrition or {}, (tags.get("targets") or {}).get("kcal"))
    banned = safety.check_banned_words(text)
    return {
        "flags": flags,
        "banned_words": banned,
        "tips": safety.special_tips(tags),
        "medical_question": safety.is_medical_question(text),
    }


# ---------------------------------------------------------------- 注册表（供 A4 函数调用）

@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    handler: Callable[[dict, dict], Awaitable[dict]]
    write: bool = False
    label: str = ""


async def _h_search(args: dict, ctx: dict) -> dict:
    requirement = AgentRequirement.model_validate(args).model_dump(exclude_none=True)
    top_k = max(1, min(int(args.get("top_k") or 6), 20))
    return await t03_search_recipes(requirement, ctx["user_id"], top_k)


async def _h_match(args: dict, ctx: dict) -> dict:
    return await t04_match_by_ingredients(args.get("items") or [], ctx["user_id"])


async def _h_nutrition(args: dict, ctx: dict) -> dict:
    async with AsyncSessionLocal() as db:
        recipe = await load_recipe(db, int(args["recipe_id"]))
        if recipe is None:
            return {"error": "菜谱不存在"}
        nutrition = t06_calc_recipe_nutrition(recipe)
        return {
            "recipe_id": recipe.id,
            "name": recipe.name,
            "nutrition": nutrition,
            "compare": compare_with_targets(nutrition, ctx["targets"]),
            "flags": safety.health_flags(nutrition),
        }


async def _h_diary(args: dict, ctx: dict) -> dict:
    start = _safe_date(args.get("start"))
    end = _safe_date(args.get("end")) or start
    return await t09_get_diary(start, end, ctx["user_id"])


def _safe_date(value) -> str:
    """模型可能传“今天”“昨天”或空值，统一兜底到今天，避免查出空结果"""
    from datetime import date, datetime, timedelta

    today = date.today()
    text = str(value or "").strip()
    if not text:
        return today.isoformat()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        pass
    if "昨天" in text:
        return (today - timedelta(days=1)).isoformat()
    return today.isoformat()


async def _h_log(args: dict, ctx: dict) -> dict:
    return await t10_log_meal(
        entries=args.get("entries") or [],
        log_date=args.get("date") or _today(),
        meal_type=args.get("meal_type") or "lunch",
        idem_key=f"{ctx['session_id']}:{ctx['step']}",
        user_id=ctx["user_id"],
    )


def _today() -> str:
    from datetime import date

    return date.today().isoformat()


TOOLS: dict[str, ToolSpec] = {
    "search_recipes": ToolSpec(
        name="search_recipes",
        label="正在检索菜谱",
        description="按口味、菜系、分类、最长烹饪时间等条件检索菜谱，返回菜谱列表。过敏原与忌口由系统自动过滤。",
        parameters={
            "type": "object",
            "properties": {
                "taste": {"type": "string", "description": "口味，如清淡/辣/酸甜/下饭"},
                "cuisine": {"type": "string", "description": "菜系，如川菜/粤菜/江浙/家常"},
                "category": {"type": "string", "description": "分类，如家常菜/主食/凉菜/汤羹"},
                "max_minutes": {"type": "integer", "description": "最长烹饪时间（分钟）"},
                "ingredients_have": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "用户手头有的食材",
                },
                "top_k": {"type": "integer", "description": "返回数量，默认 6"},
            },
        },
        handler=_h_search,
    ),
    "match_by_ingredients": ToolSpec(
        name="match_by_ingredients",
        label="正在匹配现有食材",
        description="根据用户现有的食材，找出能做的菜谱，并给出缺少的食材与覆盖度。",
        parameters={
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "amount": {"type": "number"},
                            "unit": {"type": "string"},
                        },
                        "required": ["name"],
                    },
                }
            },
            "required": ["items"],
        },
        handler=_h_match,
    ),
    "calc_recipe_nutrition": ToolSpec(
        name="calc_recipe_nutrition",
        label="正在计算营养",
        description="计算指定菜谱每份的能量、蛋白质、脂肪、碳水、膳食纤维、钠，并与每日目标对比。",
        parameters={
            "type": "object",
            "properties": {"recipe_id": {"type": "integer"}},
            "required": ["recipe_id"],
        },
        handler=_h_nutrition,
    ),
    "get_diary": ToolSpec(
        name="get_diary",
        label="正在读取饮食日志",
        description="查询某天或某段时间的饮食记录与营养汇总。",
        parameters={
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end": {"type": "string", "description": "结束日期 YYYY-MM-DD"},
            },
        },
        handler=_h_diary,
    ),
    "log_meal": ToolSpec(
        name="log_meal",
        label="正在准备写入饮食记录",
        description="把一餐写入饮食日志。这是写操作，必须先向用户确认（系统会弹出确认卡片）。",
        parameters={
            "type": "object",
            "properties": {
                "date": {"type": "string"},
                "meal_type": {
                    "type": "string",
                    "enum": ["breakfast", "lunch", "dinner", "snack"],
                },
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "recipe_id": {"type": "integer"},
                            "food_name": {"type": "string"},
                            "grams": {"type": "number"},
                            "servings": {"type": "number"},
                        },
                    },
                },
            },
            "required": ["meal_type", "entries"],
        },
        handler=_h_log,
        write=True,
    ),
}


def tool_schemas(names: list[str]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": TOOLS[n].name,
                "description": TOOLS[n].description,
                "parameters": TOOLS[n].parameters,
            },
        }
        for n in names
        if n in TOOLS
    ]


async def run_tool(name: str, args: dict, ctx: dict, *, allowed: list[str]) -> dict:
    spec = TOOLS.get(name)
    if spec is None or name not in allowed:
        return {"error": "当前流程不允许调用这个工具"}
    # 模型声明“已确认”不构成授权，写入只允许从服务端确认节点进入。
    if spec.write:
        return {"error": "写入必须通过用户确认卡片"}
    if not isinstance(args, dict):
        return {"error": "工具参数必须是对象"}
    try:
        return await spec.handler(args, ctx)
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"工具 {name} 执行失败")
        return {"error": f"工具执行失败：{type(exc).__name__}"}
