"""一日膳食计划与采购清单（U-18）

设计约束：
- 计划完全由确定性规则生成，不调用 LLM；
- 复用推荐服务的硬约束过滤、二次校验与营养计算；
- restricted 用户只给通用浏览结果，不按个人热量目标分配。
"""
from collections import OrderedDict
from datetime import date as date_type
import json
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Recipe, RecipeIngredient
from app.services import recipe as recipe_service
from app.services.hard_filter import second_check
from app.services.normalize import STAPLE_SEASONINGS
from app.services.targets import compare_with_targets, nutrition_fit

NUTRIENTS = ("kcal", "protein", "fat", "carbs", "fiber", "sodium")
MEAL_SLOTS = (
    ("breakfast", "早餐", 0.3),
    ("lunch", "午餐", 0.4),
    ("dinner", "晚餐", 0.3),
)

# 采购清单分组只做展示，不影响计算
CATEGORY_HINTS = (
    ("乳制品", ("牛奶", "酸奶", "奶油", "芝士", "奶酪")),
    ("蔬菜", ("菜", "瓜", "茄", "椒", "萝卜", "菌", "菇", "笋", "藕", "豆芽", "番茄", "土豆", "洋葱", "菠菜", "芹菜")),
    ("肉蛋水产", ("肉", "鸡", "鸭", "牛", "猪", "羊", "鱼", "虾", "蟹", "蛋", "贝", "排骨")),
    ("主食豆制品", ("米", "面", "粉", "馒头", "面包", "豆腐", "豆干", "腐竹", "燕麦", "年糕")),
    ("调料", ("盐", "油", "酱", "醋", "糖", "料酒", "葱", "姜", "蒜", "椒粉", "鸡精", "味精", "淀粉", "蚝油")),
)
CATEGORY_ORDER = {"蔬菜": 0, "肉蛋水产": 1, "乳制品": 2, "主食豆制品": 3, "调料": 4, "其他": 5}


def _category_of(name: str) -> str:
    for category, hints in CATEGORY_HINTS:
        if any(hint in name for hint in hints):
            return category
    return "其他"


def _sum_nutrition(meals: list[dict]) -> tuple[dict, list[str]]:
    totals: dict[str, Optional[float]] = {key: None for key in NUTRIENTS}
    missing: list[str] = []
    for key in NUTRIENTS:
        values = [m["nutrition"].get(key) for m in meals if m["nutrition"].get(key) is not None]
        if values:
            totals[key] = round(sum(float(v) for v in values), 1)
        else:
            missing.append(key)
    return totals, missing


def _breakfast_bonus(recipe: Recipe) -> float:
    """早餐优先主食/粥面/清淡标签，避免重辣菜。"""
    tags = set(json.loads(recipe.tags or "[]"))
    bonus = 0.0
    if recipe.category in ("主食", "早餐", "粥", "面食"):
        bonus += 0.15
    if tags & {"清淡", "早餐", "蒸"}:
        bonus += 0.1
    if "辣" in tags or "重辣" in tags:
        bonus -= 0.2
    return bonus


async def build_day_plan(
    db: AsyncSession,
    user_id: str,
    tags: dict,
    targets: dict,
    meal_count: int = 3,
    day: date_type | None = None,
    exclude_ids: list[int] | None = None,
) -> dict:
    requirement = {"max_minutes": tags.get("max_minutes")}
    ranked = await recipe_service.search_scored(
        db, requirement, tags, top_k=40, user_id=user_id
    )

    meals: list[dict] = []
    used: set[int] = set(exclude_ids or [])
    restricted = bool(targets.get("restricted"))

    slots = MEAL_SLOTS[:meal_count] if meal_count >= 3 else MEAL_SLOTS[1:3]
    for slot, label, share in slots:
        best: Optional[tuple[float, dict]] = None
        for item in ranked:
            recipe = item["recipe"]
            if recipe.id in used:
                continue
            problems = second_check(recipe, tags)
            if problems:
                continue
            nutrition = recipe_service.recipe_nutrition(recipe)
            fit = None
            if not restricted:
                fit = nutrition_fit(nutrition, targets, share)
            key = (fit if fit is not None else 0.5) + item["score"] / 1000.0
            if slot == "breakfast":
                key += _breakfast_bonus(recipe)
            if best is None or key > best[0]:
                best = (key, {"recipe": recipe, "nutrition": nutrition, "fit": fit})
        if best is None:
            continue
        chosen = best[1]
        used.add(chosen["recipe"].id)
        meals.append(
            {
                "slot": slot,
                "label": label,
                "share": share if not restricted else None,
                "recipe": recipe_service.recipe_to_brief(
                    chosen["recipe"], chosen["nutrition"]
                ).model_dump(),
                "nutrition": chosen["nutrition"],
                "fit": chosen["fit"],
                "reason": (
                    "通用浏览，不按个人热量目标分配"
                    if restricted
                    else f"按{label}约 {int(share * 100)}% 的目标能量挑选"
                ),
            }
        )

    totals, missing = _sum_nutrition(meals)
    coverage_values = [m["nutrition"].get("coverage", 0.0) for m in meals]
    totals["coverage"] = (
        round(sum(coverage_values) / len(coverage_values), 3) if coverage_values else 0.0
    )
    totals["warnings"] = []
    if missing:
        totals["warnings"].append("部分营养项在所有菜谱中都缺数据，汇总值为空")

    notes = [
        "计划为规则生成，仅作参考，不构成医疗建议。",
        "已应用过敏原、忌口、素食/纯素与厨具硬约束。",
    ]
    if missing:
        notes.append("部分食材营养数据缺失，汇总值可能偏低。")
    if restricted:
        notes.append(targets.get("reason") or "当前档案不输出个性化热量目标。")

    return {
        "date": (day or date_type.today()).isoformat(),
        "meal_count": len(meals),
        "meals": meals,
        "totals": totals,
        "compare": compare_with_targets(totals, targets),
        "targets": {
            "kcal": None if restricted else targets.get("kcal"),
            "protein_g": None if restricted else targets.get("protein_g"),
            "fat_g": None if restricted else targets.get("fat_g"),
            "carbs_g": None if restricted else targets.get("carbs_g"),
            "fiber_g": None if restricted else targets.get("fiber_g"),
            "restricted": restricted,
        },
        "basis": [
            "早餐 30% / 午餐 40% / 晚餐 30% 分配目标能量",
            "候选先过硬约束过滤，输出前再做二次校验",
            "营养值按菜谱食材确定性计算，缺失保持为空",
        ],
        "notes": notes,
        "ai_generated": False,
    }


async def build_shopping_list(
    db: AsyncSession,
    recipe_ids: list[int],
    include_staples: bool = False,
) -> dict:
    unique_ids = list(OrderedDict.fromkeys(recipe_ids))
    rows = (
        await db.execute(
            select(Recipe)
            .where(Recipe.id.in_(unique_ids))
            .options(
                selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
            )
        )
    ).scalars().all()
    by_id = {recipe.id: recipe for recipe in rows}
    found = [by_id[rid] for rid in unique_ids if rid in by_id]
    missing_ids = [rid for rid in unique_ids if rid not in by_id]

    aggregated: dict[str, dict] = {}
    staples: set[str] = set()
    for recipe in found:
        for ri in recipe.ingredients:
            name = ri.ingredient.name
            is_staple = name in STAPLE_SEASONINGS
            if is_staple and not include_staples:
                staples.add(name)
                continue
            unit = (ri.unit or "g").strip()
            assumed = unit in ("适量", "少许", "")
            amount = None if assumed else round(float(ri.amount or 0.0), 1)
            entry = aggregated.setdefault(
                name,
                {
                    "name": name,
                    "category": _category_of(name),
                    "recipes": [],
                    "assumed": False,
                    "staple": is_staple,
                    "details": OrderedDict(),
                },
            )
            unit_key = "适量" if assumed else unit
            entry["details"][unit_key] = None if assumed else round(
                (entry["details"].get(unit_key) or 0.0) + float(amount or 0.0), 1
            )
            entry["assumed"] = entry["assumed"] or assumed
            if recipe.name not in entry["recipes"]:
                entry["recipes"].append(recipe.name)

    buy_items = []
    for entry in aggregated.values():
        details = [
            {"amount": amount, "unit": unit}
            for unit, amount in sorted(
                entry["details"].items(), key=lambda pair: (pair[1] is None, pair[0])
            )
        ]
        single = details[0] if len(details) == 1 else None
        buy_items.append(
            {
                "name": entry["name"],
                "amount": single["amount"] if single else None,
                "unit": single["unit"] if single else "",
                "display": " + ".join(
                    f"{d['amount']:g}{d['unit']}" if d["amount"] is not None else d["unit"]
                    for d in details
                ),
                "details": details,
                "category": entry["category"],
                "recipes": entry["recipes"],
                "assumed": entry["assumed"],
                "staple": entry["staple"],
            }
        )

    items = sorted(
        buy_items,
        key=lambda item: (CATEGORY_ORDER.get(item["category"], 9), item["name"]),
    )
    return {
        "items": items,
        "staples": sorted(staples),
        "total": len(items),
        "recipe_ids": [recipe.id for recipe in found],
        "missing_recipe_ids": missing_ids,
        "include_staples": include_staples,
        "note": "适量/少许按默认用量估算；常备调料默认视为家中已有。",
        "ai_generated": False,
    }
