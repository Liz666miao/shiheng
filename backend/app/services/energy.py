"""
能量估算模块（任务书 U-02）

BMR（基础代谢率）—— Mifflin-St Jeor 公式
- 男：BMR = 10×体重kg + 6.25×身高cm − 5×年龄 + 5
- 女：BMR = 10×体重kg + 6.25×身高cm − 5×年龄 − 161

TDEE（每日总能量消耗）= BMR × 活动系数
- 久坐 1.2 / 轻度 1.375 / 中度 1.55 / 高度 1.725 / 极高 1.9
"""
from typing import Optional, Literal
from decimal import Decimal, ROUND_HALF_UP

Gender = Literal["male", "female"]
ActivityLevel = Literal["sedentary", "light", "moderate", "active", "very_active"]

ACTIVITY_FACTORS: dict[ActivityLevel, float] = {
    "sedentary": 1.2,      # 久坐
    "light": 1.375,        # 轻度活动（每周1-3次）
    "moderate": 1.55,      # 中度活动（每周3-5次）
    "active": 1.725,       # 高度活动（每周6-7次）
    "very_active": 1.9,    # 极高活动（体力劳动）
}

# 安全下限（行业惯例，非医学结论）
MIN_KCAL_FEMALE = 1200
MIN_KCAL_MALE = 1500


def _round(value: float, digits: int = 0) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calc_bmr(gender: Gender, weight_kg: float, height_cm: float, age: int) -> float:
    """计算基础代谢率。仅适用于成年人（≥18岁）"""
    if age < 18:
        raise ValueError("Mifflin-St Jeor 公式仅适用于成年人（≥18岁）")
    if gender == "male":
        return 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
    return 10 * weight_kg + 6.25 * height_cm - 5 * age - 161


def calc_tdee(
    gender: Gender,
    weight_kg: float,
    height_cm: float,
    age: int,
    activity: ActivityLevel,
) -> dict:
    """
    计算每日总能量消耗。
    返回 {bmr, tdee, activity_factor}
    """
    bmr = calc_bmr(gender, weight_kg, height_cm, age)
    factor = ACTIVITY_FACTORS[activity]
    return {
        "bmr": _round(bmr),
        "tdee": _round(bmr * factor),
        "activity_factor": factor,
    }


def calc_daily_targets(
    gender: Gender,
    weight_kg: float,
    height_cm: float,
    age: int,
    activity: ActivityLevel,
    goal: Literal["lose", "gain", "maintain", "control_sugar"] = "maintain",
) -> dict:
    """
    计算每日热量与宏量营养素目标。

    Args:
        goal: 减脂/增肌/维持/控糖

    Returns:
        {kcal, protein_g, fat_g, carbs_g, fiber_g, restricted, reason}
    """
    tdee_info = calc_tdee(gender, weight_kg, height_cm, age, activity)
    tdee = tdee_info["tdee"]
    bmr = tdee_info["bmr"]

    # 安全下限
    min_kcal = MIN_KCAL_MALE if gender == "male" else MIN_KCAL_FEMALE

    # 目标热量
    if goal == "lose":
        raw_kcal = int(tdee * 0.8)  # 缺口不超过20%
        kcal = max(min_kcal, bmr, raw_kcal)
    elif goal == "gain":
        raw_kcal = int(tdee * 1.1)  # 小幅盈余
        kcal = raw_kcal
    else:
        raw_kcal = tdee
        kcal = raw_kcal

    # 宏量营养素分配（可接受范围）
    # 蛋白质：减脂/增肌 1.6-2.0 g/kg，维持 1.0-1.2 g/kg
    if goal in ("lose", "gain"):
        protein_g = _round(weight_kg * 1.8)
    else:
        protein_g = _round(weight_kg * 1.2)

    # 脂肪：20-30% 总热量
    fat_g = _round(kcal * 0.25 / 9)

    # 碳水：剩余热量
    carbs_g = _round((kcal - protein_g * 4 - fat_g * 9) / 4)

    # 膳食纤维：25-30g
    fiber_g = 25

    return {
        **tdee_info,
        "kcal": kcal,
        "kcal_raw": raw_kcal,
        "protein_g": protein_g,
        "fat_g": fat_g,
        "carbs_g": carbs_g,
        "fiber_g": fiber_g,
        "min_kcal": min_kcal,
        "restricted": False,
    }


def is_restricted(age: int, bmi: Optional[float] = None, goal: str = "") -> tuple[bool, str]:
    """
    判断是否为受限用户（不提供个性化热量目标）。
    返回 (is_restricted, reason)
    """
    if age < 18:
        return True, "未成年人不适用个性化热量目标，请咨询专业人员"
    if bmi is not None and bmi < 18.5 and goal == "lose":
        return True, "BMI 低于 18.5 选择减脂，请咨询专业人员"
    return False, ""
