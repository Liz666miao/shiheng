"""按现有食材找菜（任务书 T-04 / U-09 / W2）"""
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Recipe
from app.services.hard_filter import fetch_candidates, second_check
from app.services.normalize import (
    STAPLE_SEASONINGS,
    build_food_index,
    normalize_items,
    unresolved_items,
)

# 替换建议规则（T-12 ☆）：只给规则表里的建议，不由模型编造
SUBSTITUTE_RULES: dict[str, list[str]] = {
    "鸡胸肉": ["鸡腿肉（去皮）", "猪瘦肉"],
    "五花肉": ["猪瘦肉", "牛肉"],
    "牛肉": ["鸡腿肉", "猪瘦肉"],
    "虾仁": ["鸡胸肉", "豆腐"],
    "草鱼": ["鲈鱼", "鳕鱼"],
    "豆腐": ["豆腐干", "鸡蛋"],
    "牛奶": ["酸奶", "豆浆"],
    "面条": ["米粉", "荞麦面"],
    "米饭": ["糙米饭", "小米饭"],
    "大米": ["小米", "黑米"],
    "黄油": ["食用油"],
}


def suggest_substitutes(missing: list[str]) -> list[dict]:
    suggestions = []
    for name in missing:
        options = SUBSTITUTE_RULES.get(name)
        if options:
            suggestions.append({"missing": name, "options": options})
    return suggestions


async def match_by_ingredients(
    db: AsyncSession,
    raw_items: list[dict],
    tags: dict,
    assume_staples: bool = True,
    top_k: int = 10,
    max_minutes: int | None = None,
) -> dict:
    """
    返回 {items, unresolved, matches}
    matches 每项含 have / missing / coverage / substitutes
    """
    index, _ = await build_food_index(db)
    items = normalize_items(raw_items, index)

    have_names = {item["name"] for item in items if item["status"] != "unresolved"}
    if assume_staples:
        have_names |= STAPLE_SEASONINGS

    recipes: list[Recipe] = await fetch_candidates(
        db,
        allergen_codes=tags.get("allergen_codes"),
        dislikes=tags.get("dislikes"),
        diet_type=tags.get("diet_type") or "normal",
        max_minutes=max_minutes,
        cookware=tags.get("cookware"),
    )

    matches = []
    for recipe in recipes:
        problems = second_check(recipe, tags)
        if problems:
            continue

        required = [ri.ingredient.name for ri in recipe.ingredients]
        if not required:
            continue

        have = [n for n in required if n in have_names]
        missing = [n for n in required if n not in have_names]
        # 只算“主料”更重要：调料缺失不影响可做性，单独放 seasoning_missing
        seasoning_missing = [n for n in missing if n in STAPLE_SEASONINGS]
        core_missing = [n for n in missing if n not in STAPLE_SEASONINGS]
        core_required = [n for n in required if n not in STAPLE_SEASONINGS]

        coverage = round(len([n for n in core_required if n in have]) / len(core_required), 3) if core_required else 0.0

        matches.append(
            {
                "recipe": recipe,
                "have": have,
                "missing": missing,
                "core_missing": core_missing,
                "seasoning_missing": seasoning_missing,
                "coverage": coverage,
                "substitutes": suggest_substitutes(core_missing),
            }
        )

    preferred_cuisine = tags.get("cuisine") or ""
    matches.sort(
        key=lambda m: (
            -m["coverage"],
            len(m["core_missing"]),
            0 if m["recipe"].cuisine == preferred_cuisine else 1,
            m["recipe"].minutes,
        )
    )
    # 主料一个都没覆盖的菜不叫“能做”，直接剔除，避免把“仅调料匹配”当结果
    ranked = [m for m in matches if m["coverage"] > 0]

    return {
        "items": items,
        "unresolved": unresolved_items(items),
        "assumed": [i for i in items if i["status"] == "assumed"],
        "matches": ranked[:top_k],
        "total": len(ranked),
    }


def recipe_have_missing(recipe: Recipe, have_names: set[str]) -> tuple[list[str], list[str], float]:
    required = [ri.ingredient.name for ri in recipe.ingredients]
    have = [n for n in required if n in have_names]
    missing = [n for n in required if n not in have_names]
    coverage = round(len(have) / len(required), 3) if required else 0.0
    return have, missing, coverage
