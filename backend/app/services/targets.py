"""每日目标对比（任务书 T-08）

restricted 用户只返回通用标记，不返回达成率。
"""
NUTRIENT_KEYS = ("kcal", "protein", "fat", "carbs", "fiber", "sodium")

FIELD_TO_TARGET = {
    "kcal": "kcal",
    "protein": "protein_g",
    "fat": "fat_g",
    "carbs": "carbs_g",
    "fiber": "fiber_g",
}


def _ratio(actual, target):
    if actual is None or target is None or float(target) <= 0:
        return None
    return round(float(actual) / float(target), 3)


def compare_with_targets(nutrition: dict, targets: dict) -> dict:
    restricted = bool(targets.get("restricted"))
    ratios: dict[str, float | None] = {}
    for field, target_key in FIELD_TO_TARGET.items():
        ratios[field] = (
            None if restricted else _ratio(nutrition.get(field), targets.get(target_key))
        )
    return {
        "restricted": restricted,
        "ratios": ratios,
        "kcal_target": None if restricted else targets.get("kcal"),
        "note": targets.get("reason", "") if restricted else "",
    }


def nutrition_fit(nutrition: dict, targets: dict, meal_share: float = 1 / 3) -> float | None:
    """营养目标贴合度 0~1，用于排序加分；覆盖度不足时调用方不应使用"""
    if targets.get("restricted") or not targets.get("kcal"):
        return None
    kcal = nutrition.get("kcal")
    if kcal is None:
        return None
    expected = float(targets["kcal"]) * meal_share
    diff = abs(float(kcal) - expected) / expected
    return round(max(0.0, 1 - diff), 3)
