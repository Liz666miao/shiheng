"""按食材找菜、文本食谱分析、营养解读接口（U-P5 / U-P10 / U-13）"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import generate, tools
from app.api.deps import current_user
from app.db.database import get_db
from app.schemas.agent import MatchRequest, TextAnalyzeRequest
from app.schemas.kitchen import TextConfirmRequest
from app.services import matcher, normalize, safety, security_gateway
from app.services.nutrition import calc_nutrition
from app.services.profile import compute_targets, get_profile, profile_tags
from app.services.targets import compare_with_targets

router = APIRouter(tags=["找菜与分析"])


@router.post("/match/by-ingredients")
async def match_by_ingredients(
    payload: MatchRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    profile = await get_profile(db, user_id)
    tags = profile_tags(profile)
    result = await matcher.match_by_ingredients(
        db,
        payload.items,
        tags,
        assume_staples=payload.assume_staples,
        top_k=payload.top_k,
        max_minutes=payload.max_minutes,
    )
    return {
        "items": result["items"],
        "unresolved": result["unresolved"],
        "assumed": result["assumed"],
        "total": result["total"],
        "matches": [
            {
                "recipe_id": m["recipe"].id,
                "name": m["recipe"].name,
                "category": m["recipe"].category,
                "minutes": m["recipe"].minutes,
                "difficulty": m["recipe"].difficulty,
                "have": m["have"],
                "missing": m["missing"],
                "core_missing": m["core_missing"],
                "seasoning_missing": m["seasoning_missing"],
                "coverage": m["coverage"],
                "substitutes": m["substitutes"],
            }
            for m in result["matches"]
        ],
        "ai_generated": False,
    }


@router.post("/analyze/text")
async def analyze_text(
    payload: TextAnalyzeRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """U-13 第一步：抽取 + 标准化，返回给用户确认（HC-2），此时不计算"""
    guard = await security_gateway.check_text(payload.text, user_id=user_id)
    if not guard.get("pass"):
        raise HTTPException(status_code=400, detail="这个内容不能处理，请只填写食谱与食材用量")
    extracted = await generate.extract_recipe_text(payload.text)
    if not extracted["items"]:
        raise HTTPException(status_code=422, detail="没有从文本里识别出食材，请检查格式或手动补充")

    index, _ = await normalize.build_food_index(db)
    items = normalize.normalize_items(extracted["items"], index)

    return {
        "name": extracted["name"],
        "servings": extracted["servings"],
        "items": items,
        "unresolved": [i for i in items if i["status"] == "unresolved"],
        "assumed": [i for i in items if i["status"] == "assumed"],
        "confirmed": False,
        "ai_generated": extracted["source"] == "model",
        "source": extracted["source"],
        "notice": ("食材由 AI 抽取" if extracted["source"] == "model" else "食材由规则抽取")
        + "，请确认食材与克数后再计算，未确认不会生成营养数值。",
    }


@router.post("/analyze/text/confirm")
async def analyze_text_confirm(
    payload: TextConfirmRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """U-13 第二步：用户确认后走确定性计算"""
    index, foods = await normalize.build_food_index(db)
    # 客户端的 food_id/status 不是可信匹配证据，必须按库中的名称/别名重新解析。
    try:
        normalized = normalize.normalize_items(
            [item.model_dump(exclude_none=True, exclude={"status", "ignored"}) for item in payload.items],
            index,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="食材用量或单位无效，请检查后重新确认") from exc
    db_map = {
        f.name: {
            "kcal": f.kcal, "protein": f.protein, "fat": f.fat, "carbs": f.carbs,
            "fiber": f.fiber, "sodium": f.sodium, "edible_rate": f.edible_rate,
        }
        for f in foods
    }
    calc_items = []
    for item, source in zip(normalized, payload.items):
        if source.ignored or source.status == "ignored":
            # 忽略仅跳过营养值，不移除质量，否则会虚增 coverage。
            item = {**item, "food_id": None, "status": "ignored"}
        calc_items.extend(normalize.to_calc_input([item]))
    nutrition = calc_nutrition(calc_items, payload.servings, db_map)

    profile = await get_profile(db, user_id)
    targets = compute_targets(profile)
    compare = compare_with_targets(nutrition, targets)
    flags = safety.health_flags(nutrition, targets.get("kcal"), 1 / 3)
    blocks = await generate.interpret_nutrition(nutrition, compare, flags)

    return {
        "name": payload.name,
        "servings": payload.servings,
        "nutrition": nutrition,
        "compare": compare,
        "flags": flags,
        "blocks": blocks,
        "ai_generated": any(block.get("source") == "model" for block in blocks),
        "notice": safety.DISCLAIMER,
    }


@router.post("/recipes/{recipe_id}/interpret")
async def interpret_recipe(
    recipe_id: int,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """U-P4 菜谱营养的 LLM 解读（数值来自确定性计算）"""
    recipe = await tools.load_recipe(db, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="菜谱不存在")

    nutrition = tools.t06_calc_recipe_nutrition(recipe)
    profile = await get_profile(db, user_id)
    targets = compute_targets(profile)
    compare = compare_with_targets(nutrition, targets)
    flags = safety.health_flags(nutrition, targets.get("kcal"), 1 / 3)
    blocks = await generate.interpret_nutrition(nutrition, compare, flags)
    return {
        "recipe_id": recipe.id,
        "nutrition": nutrition,
        "compare": compare,
        "flags": flags,
        "blocks": blocks,
        "ai_generated": any(block.get("source") == "model" for block in blocks),
        "notice": safety.DISCLAIMER,
    }
