"""饮食日志与统计（任务书 T-09 / T-10 / U-14 / W4）

- 幂等写入：外部 idem_key 按用户隔离后存储
- 新菜谱项服务端写入每份营养快照；无有效快照的历史项仍实时计算
- 汇总与目标对比由程序完成，restricted 用户只展示摄入
"""
import hashlib
import json
import math
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Ingredient, MealLog, Recipe, RecipeIngredient
from app.services import meal_parse
from app.services.nutrition import calc_nutrition
from app.services.profile import DEFAULT_USER, compute_targets, get_profile
from app.services.recipe import recipe_nutrition

NUTRIENT_KEYS = ("kcal", "protein", "fat", "carbs", "fiber", "sodium")
MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")


def _scale(nutrition: dict, factor: float) -> dict:
    out = {}
    for key in NUTRIENT_KEYS:
        value = nutrition.get(key)
        out[key] = round(float(value) * factor, 1) if isinstance(value, (int, float)) else None
    return out


async def _recipe_map(db: AsyncSession, ids: list[int]) -> dict[int, Recipe]:
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(Recipe)
            .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
            .where(Recipe.id.in_(ids))
        )
    ).scalars().all()
    return {r.id: r for r in rows}


def _valid_snapshot(value) -> bool:
    """空对象/非法历史 JSON 不算快照；显式的 None 和数值 0 均有效。"""
    return (
        isinstance(value, dict)
        and any(key in value for key in NUTRIENT_KEYS)
        and all(
            nutrient is None or (
                isinstance(nutrient, (int, float))
                and not isinstance(nutrient, bool)
                and math.isfinite(nutrient)
                and nutrient >= 0
            )
            for key in NUTRIENT_KEYS
            for nutrient in [value.get(key)]
        )
    )


def _entry_nutrition(log: MealLog, recipes: dict[int, Recipe]) -> dict:
    if log.nutrition_json:
        try:
            per_serving = json.loads(log.nutrition_json)
        except (TypeError, ValueError):
            per_serving = None
        if _valid_snapshot(per_serving):
            return _scale(per_serving, log.servings or 1.0)

    if log.recipe_id and log.recipe_id in recipes:
        per_serving = recipe_nutrition(recipes[log.recipe_id])
        return _scale(per_serving, log.servings or 1.0)
    return {k: None for k in NUTRIENT_KEYS}


_IDEM_PREFIX = "idem:v1:"


def _scoped_idem_key(user_id: str, provided_key: str) -> str:
    # JSON 二元组避免 user/key 中的冒号产生碰撞；摘要不超出旧列的 120 字符。
    payload = json.dumps([user_id, provided_key], ensure_ascii=False).encode("utf-8")
    return _IDEM_PREFIX + hashlib.sha256(payload).hexdigest()


async def add_log(
    db: AsyncSession,
    log_date: str,
    meal_type: str,
    recipe_id: int | None = None,
    food_name: str = "",
    grams: float | None = None,
    servings: float = 1.0,
    nutrition: dict | None = None,
    idem_key: str | None = None,
    user_id: str = DEFAULT_USER,
) -> MealLog:
    """同一用户同一外部 key 只写一次；菜谱营养不信任调用方的快照。"""
    stored_key = _scoped_idem_key(user_id, idem_key) if idem_key else None
    if stored_key:
        exists = (
            await db.execute(select(MealLog).where(
                MealLog.user_id == user_id, MealLog.idem_key == stored_key,
            ))
        ).scalar_one_or_none()
        if exists:
            return exists
        # 仅兼容单机版 local 的旧明文 key，不迁移旧数据，也不把新内部 key 当外部 key。
        if user_id == DEFAULT_USER and not idem_key.startswith(_IDEM_PREFIX):
            legacy = (
                await db.execute(select(MealLog).where(
                    MealLog.user_id == user_id, MealLog.idem_key == idem_key,
                ))
            ).scalar_one_or_none()
            if legacy:
                return legacy

    if recipe_id is not None:
        recipes = await _recipe_map(db, [recipe_id])
        recipe = recipes.get(recipe_id)
        if recipe is None:
            raise ValueError("菜谱不存在，无法记录营养快照")
        nutrition = recipe_nutrition(recipe)
        food_name = food_name or recipe.name

    log = MealLog(
        user_id=user_id,
        log_date=log_date,
        meal_type=meal_type if meal_type in MEAL_TYPES else "lunch",
        recipe_id=recipe_id,
        food_name=food_name,
        grams=grams,
        servings=servings or 1.0,
        nutrition_json=json.dumps(nutrition or {}, ensure_ascii=False) if nutrition else "",
        idem_key=stored_key,
    )
    db.add(log)
    await db.flush()
    return log


async def list_logs(
    db: AsyncSession, start: str, end: str, user_id: str = DEFAULT_USER
) -> list[dict]:
    logs = list(
        (
            await db.execute(
                select(MealLog)
                .where(
                    MealLog.user_id == user_id,
                    MealLog.log_date >= start,
                    MealLog.log_date <= end,
                )
                .order_by(MealLog.log_date, MealLog.id)
            )
        ).scalars().all()
    )
    recipes = await _recipe_map(db, [l.recipe_id for l in logs if l.recipe_id])
    result = []
    for log in logs:
        nutrition = _entry_nutrition(log, recipes)
        result.append(
            {
                "id": log.id,
                "date": log.log_date,
                "meal_type": log.meal_type,
                "recipe_id": log.recipe_id,
                "food_name": log.food_name
                or (recipes[log.recipe_id].name if log.recipe_id in recipes else "自定义食物"),
                "grams": log.grams,
                "servings": log.servings,
                "nutrition": nutrition,
            }
        )
    return result


async def delete_log(db: AsyncSession, log_id: int, user_id: str = DEFAULT_USER) -> bool:
    log = (
        await db.execute(
            select(MealLog).where(MealLog.id == log_id, MealLog.user_id == user_id)
        )
    ).scalar_one_or_none()
    if log is None:
        return False
    await db.delete(log)
    await db.flush()
    return True


def _sum_entries(entries: list[dict]) -> dict:
    totals: dict[str, float | None] = {}
    for key in NUTRIENT_KEYS:
        values = [
            e["nutrition"].get(key)
            for e in entries
            if isinstance(e["nutrition"].get(key), (int, float))
        ]
        totals[key] = round(sum(values), 1) if values else None
    return totals


def _ratio(actual: float | None, target: float | None) -> float | None:
    if actual is None or target is None or target <= 0:
        return None
    return round(actual / target, 3)


def _compare(totals: dict, targets: dict, restricted: bool) -> dict:
    if restricted:
        return {"restricted": True, "kcal_ratio": None, "protein_ratio": None,
                "fat_ratio": None, "carbs_ratio": None, "balance": ""}
    return {
        "restricted": False,
        "kcal_ratio": _ratio(totals.get("kcal"), targets.get("kcal")),
        "protein_ratio": _ratio(totals.get("protein"), targets.get("protein_g")),
        "fat_ratio": _ratio(totals.get("fat"), targets.get("fat_g")),
        "carbs_ratio": _ratio(totals.get("carbs"), targets.get("carbs_g")),
        "fiber_ratio": _ratio(totals.get("fiber"), targets.get("fiber_g")),
        "balance": _balance_text(totals, targets),
    }


def _balance_text(totals: dict, targets: dict) -> str:
    kcal = totals.get("kcal")
    target = targets.get("kcal")
    if kcal is None or target is None or target <= 0:
        return "今天还没有足够的记录，先把三餐记下来吧。"
    ratio = kcal / target
    if ratio < 0.7:
        return "今天摄入低于目标，可以适当补充主食和蛋白质。"
    if ratio > 1.2:
        return "今天摄入高于目标，明天可以清淡一些。"
    return "今天的总热量在目标范围内，保持下去就好。"


async def daily_summary(
    db: AsyncSession, log_date: str, user_id: str = DEFAULT_USER
) -> dict:
    entries = await list_logs(db, log_date, log_date, user_id)
    profile = await get_profile(db, user_id)
    targets = compute_targets(profile)
    totals = _sum_entries(entries)

    by_meal: dict[str, list[dict]] = {m: [] for m in MEAL_TYPES}
    for entry in entries:
        by_meal.setdefault(entry["meal_type"], []).append(entry)

    return {
        "date": log_date,
        "entries": entries,
        "by_meal": by_meal,
        "totals": totals,
        "targets": targets,
        "compare": _compare(totals, targets, targets["restricted"]),
        "restricted": targets["restricted"],
    }


def _range_dates(range_key: str, month: str | None = None) -> tuple[date, date]:
    """统计区间：近 7 天 / 近 30 天 / 自然月（当前月截至今天）"""
    today = date.today()
    if range_key == "month":
        try:
            year, mon = (int(x) for x in (month or "").split("-")[:2])
            start = date(year, mon, 1)
        except (TypeError, ValueError):
            start = date(today.year, today.month, 1)
        if start.year == today.year and start.month == today.month:
            return start, today
        next_month = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        return start, next_month - timedelta(days=1)
    days = 30 if range_key == "30" else 7
    return today - timedelta(days=days - 1), today


async def stats(
    db: AsyncSession,
    days: int = 7,
    user_id: str = DEFAULT_USER,
    range_key: str | None = None,
    month: str | None = None,
) -> dict:
    """日/周/月趋势：返回逐日汇总与平均摄入"""
    key = range_key or ("30" if days == 30 else "7")
    if key not in ("7", "30", "month"):
        key = "7"
    start, end = _range_dates(key, month)
    entries = await list_logs(db, start.isoformat(), end.isoformat(), user_id)
    profile = await get_profile(db, user_id)
    targets = compute_targets(profile)

    total_days = (end - start).days + 1
    series = []
    for offset in range(total_days):
        day = (start + timedelta(days=offset)).isoformat()
        day_entries = [e for e in entries if e["date"] == day]
        totals = _sum_entries(day_entries)
        series.append(
            {
                "date": day,
                "totals": totals,
                "kcal_ratio": _ratio(totals.get("kcal"), targets.get("kcal")),
                "meals": sorted({e["meal_type"] for e in day_entries}),
            }
        )

    logged_days = [s for s in series if s["totals"].get("kcal") is not None]
    avg_kcal = (
        round(sum(s["totals"]["kcal"] for s in logged_days) / len(logged_days), 1)
        if logged_days
        else None
    )

    return {
        "range": key,
        "month": month or (start.strftime("%Y-%m") if key == "month" else ""),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": total_days,
        "series": series,
        "avg_kcal": avg_kcal,
        "logged_days": len(logged_days),
        "targets": targets,
        "restricted": targets["restricted"],
    }


async def quick_nutrition_for_food(db: AsyncSession, name: str, grams: float) -> dict:
    """自定义食物按食材库每 100g 估算；按食材名或别名匹配，匹配不到返回空。"""
    food = await meal_parse.find_ingredient_by_name(db, name)
    if food is None:
        return {}
    db_map = {
        food.name: {
            "kcal": food.kcal,
            "protein": food.protein,
            "fat": food.fat,
            "carbs": food.carbs,
            "fiber": food.fiber,
            "sodium": food.sodium,
            "edible_rate": food.edible_rate,
        }
    }
    return calc_nutrition([{"name": food.name, "amount": grams, "unit": "g"}], 1, db_map)


async def resolve_food(db: AsyncSession, token: str) -> dict:
    """把单个食物短语解析成可记录条目：匹配食材（名/别名）、估算克数、算营养。

    返回：{raw, food_name, grams, estimated, matched, nutrition}
    matched=False 时 nutrition 为 None，前端提示「未匹配」并允许自定义记录。
    """
    raw = token.strip()
    food, grams = meal_parse.split_food_amount(raw)
    estimated = grams is None
    count = None
    if grams is None:
        food, count = meal_parse.split_count_prefix(food)
    ingredient = await meal_parse.find_ingredient_by_name(db, food)
    if ingredient is not None:
        if grams is None:
            unit = meal_parse.UNIT_WEIGHTS.get(ingredient.name)
            grams = round(unit * count, 1) if (unit and count) else meal_parse.DEFAULT_GRAMS
        nutrition = await quick_nutrition_for_food(db, ingredient.name, grams)
        return {
            "raw": raw,
            "food_name": ingredient.name,
            "grams": grams,
            "estimated": estimated,
            "matched": True,
            "nutrition": nutrition or None,
        }
    if grams is None:
        grams = meal_parse.DEFAULT_GRAMS
    return {
        "raw": raw,
        "food_name": food.strip() or raw,
        "grams": grams,
        "estimated": estimated,
        "matched": False,
        "nutrition": None,
    }


async def parse_meal_text(db: AsyncSession, text: str) -> list[dict]:
    """把一句话拆成食材条目预览（不写库）。有动词按对话规则取最后一个动词后内容，
    没有动词（餐盘直接输「一个苹果两根香蕉」）则直接按切分器拆。"""
    text = (text or "").strip()
    if not text:
        return []
    tokens = meal_parse.parse_eaten_foods(text)
    if not tokens:
        tokens = meal_parse.split_food_tokens(text)
    return [await resolve_food(db, token) for token in tokens if token.strip()]


async def add_logs_batch(
    db: AsyncSession,
    *,
    log_date: str,
    meal_type: str,
    items: list[dict],
    user_id: str = DEFAULT_USER,
    idem_key: str | None = None,
) -> list[dict]:
    """批量写入食材条目：服务端重新匹配食材并算营养，不信任前端传来的营养快照。"""
    created: list[dict] = []
    for i, item in enumerate(items or []):
        name = (item.get("food_name") or "").strip()
        grams = item.get("grams")
        try:
            grams = float(grams) if grams is not None else None
        except (TypeError, ValueError):
            grams = None
        if not name and grams is None:
            continue
        ingredient = await meal_parse.find_ingredient_by_name(db, name)
        stored_name = name
        nutrition = None
        if ingredient is not None:
            stored_name = ingredient.name
            if grams is not None and grams > 0:
                nutrition = await quick_nutrition_for_food(db, ingredient.name, grams)
        # 批次共用一个外部 idem_key 会因唯一约束/幂等跳过丢掉第二条起的食材，
        # 这里按序号派生每条的唯一键：同一批重复提交仍幂等，不同条目互不覆盖。
        item_key = f"{idem_key}:{i}" if idem_key else None
        await add_log(
            db, log_date, meal_type, food_name=stored_name, grams=grams,
            nutrition=nutrition, idem_key=item_key, user_id=user_id,
        )
        created.append({"food_name": stored_name, "grams": grams, "matched": ingredient is not None})
    return created


async def clear_all(db: AsyncSession, user_id: str = DEFAULT_USER) -> int:
    result = await db.execute(delete(MealLog).where(MealLog.user_id == user_id))
    await db.flush()
    return result.rowcount or 0
