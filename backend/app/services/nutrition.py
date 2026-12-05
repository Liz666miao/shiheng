"""
确定性营养计算模块（任务书 U-10）

设计原则：
- 纯程序计算，不依赖 LLM
- 缺失数据（null）不当 0，计入 coverage
- 单位换算统一处理
- 使用 Decimal 避免浮点累计误差
"""
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Optional

CORE_NUTRIENT_KEYS = ("kcal", "protein", "fat", "carbs", "fiber", "sodium")
# 维生素/矿物质：数据来自成分表，缺失保持 None，不参与覆盖度判定。
MICRO_NUTRIENT_KEYS = (
    "vitamin_a", "vitamin_b1", "vitamin_b2", "vitamin_c", "vitamin_e",
    "calcium", "iron", "zinc", "selenium", "potassium",
)
NUTRIENT_KEYS = CORE_NUTRIENT_KEYS + MICRO_NUTRIENT_KEYS
MAX_INGREDIENT_GRAMS = 100_000.0  # 单项最多 100kg，避免异常输入污染整餐统计


def _nonnegative_number(value, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label}必须为有限非负数") from exc
    if isinstance(value, bool) or not math.isfinite(number) or number < 0:
        raise ValueError(f"{label}必须为有限非负数")
    return number


def validate_grams(value) -> float:
    """所有入口共用质量边界；0 是有效输入，不用默认值替换。"""
    grams = _nonnegative_number(value, "grams")
    if grams > MAX_INGREDIENT_GRAMS:
        raise ValueError(f"单项质量不得超过 {MAX_INGREDIENT_GRAMS:g}g")
    return grams

# 单位换算表：非克单位 → 克（常见食材估算值）
UNIT_TO_GRAMS: dict[str, float] = {
    "g": 1.0,
    "克": 1.0,
    "kg": 1000.0,
    "千克": 1000.0,
    "个": 50.0,  # 默认一个食材 50g，具体由调用方覆盖
    "只": 50.0,
    "片": 10.0,
    "勺": 5.0,
    "汤匙": 15.0,
    "茶匙": 5.0,
    "把": 50.0,
    "颗": 100.0,  # 通用一颗约 100g，具体食材由 SPECIFIC_UNIT_GRAMS 覆盖
    "捆": 50.0,
    "小捆": 50.0,
    "根": 20.0,
    "瓣": 5.0,
    "滴": 0.05,
    "ml": 1.0,
    "毫升": 1.0,
    "适量": 0.0,  # 特殊处理
    "少许": 0.0,
}

# 特定食材的计数单位换算：通用值偏差太大时按食材覆盖
SPECIFIC_UNIT_GRAMS: dict[tuple[str, str], float] = {
    ("娃娃菜", "颗"): 300.0,  # 一颗娃娃菜可食部约 300g
}

# "适量/少许"的默认克数
ASSUMED_GRAMS: dict[str, float] = {
    "盐": 2.0,
    "油": 8.0,
    "食用油": 8.0,
    "酱油": 10.0,
    "生抽": 10.0,
    "老抽": 5.0,
    "糖": 5.0,
    "白糖": 5.0,
    "冰糖": 5.0,
    "料酒": 10.0,
    "醋": 10.0,
    "鸡精": 2.0,
    "味精": 1.0,
    "葱": 5.0,
    "姜": 3.0,
    "蒜": 3.0,
}
DEFAULT_ASSUMED_GRAMS = 5.0  # 其他食材"适量"默认 5g


def to_grams(amount: float, unit: str, ingredient_name: str = "") -> tuple[float, bool]:
    """
    将用量换算为克。
    返回 (克数, 是否为估算 assumed)
    """
    amount = _nonnegative_number(amount, "amount")
    unit = unit.strip()
    if unit in ("适量", "少许", ""):
        assumed = ASSUMED_GRAMS.get(ingredient_name, DEFAULT_ASSUMED_GRAMS)
        return assumed, True
    factor = SPECIFIC_UNIT_GRAMS.get((ingredient_name, unit), UNIT_TO_GRAMS.get(unit, 1.0))
    return validate_grams(amount * factor), False


def _safe_div(a: float, b: float) -> Optional[float]:
    if b == 0:
        return None
    return a / b


def _round(value: float | Decimal | None, digits: int = 1) -> Optional[float]:
    if value is None:
        return None
    d = Decimal(str(value)).quantize(Decimal(f"0.{'0' * digits}"), rounding=ROUND_HALF_UP)
    return float(d)


def calc_nutrition(
    ingredients: list[dict],
    servings: int = 1,
    nutrition_db: dict[str, dict] | None = None,
) -> dict:
    """
    计算菜谱营养成分。

    Args:
        ingredients: 食材列表 {name, amount, unit}；可传优先使用的 grams、assumed。
            status="ignored" 明确不查营养库，但质量仍计入覆盖度分母。
        servings: 份数
        nutrition_db: 食材营养库 {name: {kcal, protein, fat, carbs, fiber, sodium, ..., edible_rate}}

    Returns:
        {kcal, protein, fat, carbs, fiber, sodium, 维生素/矿物质..., coverage, warnings}
        缺失的营养素为 None
    """
    nutrition_db = nutrition_db or {}
    warnings: list[str] = []
    portions = _nonnegative_number(servings, "servings")
    if portions == 0:
        raise ValueError("servings 必须大于 0")

    total_mass = Decimal(0)  # 全部食材质量，包括未匹配及主动忽略项
    covered_mass = Decimal(0)  # 仅六项营养都完整的食材质量
    totals = {k: Decimal(0) for k in NUTRIENT_KEYS}
    has_data = {k: False for k in totals}

    for item in ingredients:
        name = str(item.get("name") or "").strip()
        unit = item.get("unit", "g")
        unit = "g" if unit is None else str(unit)
        if item.get("grams") not in (None, ""):
            grams, assumed = validate_grams(item["grams"]), False
        else:
            grams, assumed = to_grams(item.get("amount", 0), unit, name)
        assumed = assumed or item.get("assumed") is True or item.get("status") == "assumed"
        mass = Decimal(str(grams))
        total_mass += mass

        if assumed:
            warnings.append(f"食材「{name}」用量按 {grams:g}g 估算")
        # 不通过改名或伪造 food_id 绕过查询：ignored 是显式的仅计质量契约。
        if item.get("status") == "ignored":
            warnings.append(f"食材「{name}」已忽略营养，质量仍计入覆盖度")
            continue
        entry = nutrition_db.get(name)
        if entry is None:
            warnings.append(f"食材「{name}」未找到营养数据，质量仍计入覆盖度")
            continue

        # 覆盖度只看六项核心营养，避免微量元素缺测把整道菜的覆盖度拉低。
        missing = [key for key in CORE_NUTRIENT_KEYS if entry.get(key) is None]
        if missing:
            warnings.append(f"食材「{name}」缺失营养数据：{', '.join(missing)}，结果不完整")
        else:
            covered_mass += mass

        edible = Decimal(str(entry.get("edible_rate", 1.0)))
        factor = mass * edible / Decimal(100)
        for key in totals:
            val = entry.get(key)
            if val is not None:
                totals[key] += Decimal(str(val)) * factor
                has_data[key] = True

    # 有数据的 0 保留；没有任何来源数据的营养素仍为 None。
    per_serving = {
        key: _round(totals[key] / Decimal(str(portions))) if has_data[key] else None
        for key in totals
    }
    coverage = covered_mass / total_mass if total_mass else Decimal(0)
    return {
        **per_serving,
        "coverage": round(float(coverage), 3),
        "warnings": warnings,
    }


def calc_meal_nutrition(entries: list[dict], nutrition_db: dict | None = None) -> dict:
    """汇总一餐/一日的营养。entries: 每项 {ingredients, servings}"""
    merged = {k: 0.0 for k in NUTRIENT_KEYS}
    has_data = {k: False for k in merged}
    coverage_sum = 0.0
    count = 0

    for entry in entries:
        result = calc_nutrition(
            entry.get("ingredients", []),
            entry.get("servings", 1),
            nutrition_db,
        )
        for key in merged:
            if result.get(key) is not None:
                merged[key] += result[key]
                has_data[key] = True
        coverage_sum += result.get("coverage", 0)
        count += 1

    return {
        **{k: (_round(merged[k]) if has_data[k] else None) for k in merged},
        "coverage": round(coverage_sum / count, 3) if count else 0.0,
    }
