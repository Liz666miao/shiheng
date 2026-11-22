"""用户档案与脱敏标签（任务书 U-02/U-03/U-04、T-01）

关键约束：
- 身高、体重、年龄原值只在服务端使用，绝不进入提示词或工具入参
- 对外只暴露脱敏标签（目标类型、能量区间、过敏原代码、忌口、素食类型）
- 命中排除规则时 restricted=True，不生成个性化热量目标
"""
import json
from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import UserProfile
from app.services import config_store
from app.services.energy import calc_daily_targets, is_restricted

DEFAULT_USER = "local"

ALLERGEN_LABELS: dict[str, str] = {
    "gluten": "含麸质谷物",
    "wheat": "小麦",
    "crustacean": "甲壳类",
    "fish": "鱼类",
    "egg": "蛋类",
    "peanut": "花生",
    "soy": "大豆",
    "milk": "乳制品",
    "tree_nut": "坚果",
    "sesame": "芝麻",
    "mango": "芒果",
    "celery": "芹菜",
}

SPECIAL_LABELS: dict[str, str] = {
    "pregnancy": "孕期",
    "lactation": "哺乳期",
    "chronic": "已确诊慢性病",
    "eating_disorder": "自述饮食失调史",
    "underweight_lose": "BMI 偏低仍在减脂",
}

DIET_LABELS = {"normal": "普通饮食", "vegetarian": "素食", "vegan": "纯素"}


async def get_profile(db: AsyncSession, user_id: str = DEFAULT_USER) -> UserProfile:
    query = select(UserProfile).where(UserProfile.user_id == user_id)
    profile = (await db.execute(query)).scalar_one_or_none()
    if profile is None:
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            insert = postgresql_insert
        elif dialect == "sqlite":
            insert = sqlite_insert
        else:
            raise RuntimeError("用户档案仅支持 PostgreSQL 或显式配置的 SQLite")
        # 忽略并发创建冲突，不提交或回滚调用方事务中的其他改动。
        await db.execute(
            insert(UserProfile).values(user_id=user_id)
            .on_conflict_do_nothing(index_elements=[UserProfile.user_id])
        )
        profile = (await db.execute(query)).scalar_one()
    return profile


def _json_list(raw: str) -> list:
    try:
        value = json.loads(raw or "[]")
        return value if isinstance(value, list) else []
    except json.JSONDecodeError:
        return []


def bmi_of(profile: UserProfile) -> Optional[float]:
    if not profile.height_cm:
        return None
    return round(profile.weight_kg / (profile.height_cm / 100) ** 2, 1)


def restricted_info(profile: UserProfile) -> tuple[bool, str]:
    """命中任一排除规则即 restricted"""
    flags = _json_list(profile.special_flags)
    bmi = bmi_of(profile)
    if "pregnancy" in flags or "lactation" in flags:
        return True, "孕期/哺乳期不提供个性化热量目标，请咨询专业人员"
    if "chronic" in flags:
        return True, "已确诊慢性病不提供个性化热量目标，请遵医嘱"
    if "eating_disorder" in flags:
        return True, "存在饮食失调相关情况，不提供减重相关目标"
    if profile.age < 18:
        return True, "未成年人不适用个性化热量目标，请咨询专业人员"
    if bmi is not None and bmi < 18.5 and profile.goal == "lose":
        return True, "BMI 低于 18.5 时不做减脂目标，请咨询专业人员"
    return False, ""


def compute_targets(profile: UserProfile) -> dict:
    """服务端计算每日目标。restricted 用户只返回 BMI 与说明"""
    bmi = bmi_of(profile)
    restricted, reason = restricted_info(profile)
    if restricted:
        return {
            "bmi": bmi,
            "bmr": None,
            "tdee": None,
            "activity_factor": None,
            "kcal": None,
            "kcal_raw": None,
            "protein_g": None,
            "fat_g": None,
            "carbs_g": None,
            "fiber_g": None,
            "restricted": True,
            "reason": reason,
            "browse_only": False,
            "floor_conflict": False,
            "floor_reason": "",
            "options": [],
        }

    # HC-4 第二选项：仅浏览通用菜谱，不展示个性化目标与达成率
    if profile.target_mode == "browse":
        return {
            "bmi": bmi,
            "bmr": None,
            "tdee": None,
            "activity_factor": None,
            "kcal": None,
            "kcal_raw": None,
            "protein_g": None,
            "fat_g": None,
            "carbs_g": None,
            "fiber_g": None,
            "restricted": True,
            "reason": "你选择了仅浏览通用菜谱，不展示个性化热量目标；可随时恢复个性化目标。",
            "browse_only": True,
            "floor_conflict": False,
            "floor_reason": "",
            "options": [],
        }

    info = calc_daily_targets(
        gender=profile.gender,  # type: ignore[arg-type]
        weight_kg=profile.weight_kg,
        height_cm=profile.height_cm,
        age=profile.age,
        activity=profile.activity,  # type: ignore[arg-type]
        goal=profile.goal if profile.goal in ("lose", "gain", "maintain") else "maintain",
    )

    # 安全下限：同时受配置项控制，且不低于 BMR
    min_kcal = (
        config_store.get_int("kcal_min_male")
        if profile.gender == "male"
        else config_store.get_int("kcal_min_female")
    )
    raw_kcal = int(info.get("kcal_raw") or info["kcal"])
    floor = max(min_kcal, int(info["bmr"]))
    kcal = max(raw_kcal, floor)
    floor_conflict = raw_kcal < floor
    floor_reason = ""
    if floor_conflict:
        floor_reason = (
            f"按你的目标算出的热量 {raw_kcal} kcal 低于安全下限 {floor} kcal"
            f"（女性/男性下限 {min_kcal} kcal，且不低于基础代谢 {int(info['bmr'])} kcal），"
            "不能按这个目标执行。"
        )
    return {
        "bmi": bmi,
        **info,
        "kcal": kcal,
        "kcal_raw": raw_kcal,
        "min_kcal": min_kcal,
        "restricted": False,
        "reason": "",
        "browse_only": False,
        "floor_conflict": floor_conflict,
        "floor_reason": floor_reason,
        # 确认后不再重复弹窗；两个选项都不提供绕过下限的入口
        "options": (
            [
                {"key": "adjust", "label": f"按安全下限调整为 {kcal} kcal", "desc": floor_reason},
                {"key": "browse", "label": "仅浏览通用菜谱", "desc": "不展示个性化目标与达成率"},
            ]
            if floor_conflict and not profile.target_confirmed
            else []
        ),
        "goal_note": "控糖仅作为低糖偏好标签，不构成血糖管理建议"
        if profile.goal == "control_sugar"
        else "",
    }


def apply_target_decision(profile: UserProfile, action: str) -> None:
    """HC-4 用户选择：adjust=接受下限目标；browse=仅浏览通用菜谱"""
    if action == "browse":
        profile.target_mode = "browse"
    else:
        profile.target_mode = "auto"
    profile.target_confirmed = True


def profile_tags(profile: UserProfile) -> dict:
    """脱敏标签：不含身高、体重、年龄原值"""
    targets = compute_targets(profile)
    restricted = targets["restricted"]
    kcal = targets.get("kcal")
    return {
        "goal": profile.goal,
        "kcal_range": (
            f"{int(kcal * 0.9)}-{int(kcal * 1.1)}"
            if kcal
            else "restricted"
        ),
        "protein_g": targets.get("protein_g"),
        "allergen_codes": _json_list(profile.allergy_codes),
        "allergen_labels": [
            ALLERGEN_LABELS.get(c, c) for c in _json_list(profile.allergy_codes)
        ],
        "dislikes": _json_list(profile.dislikes),
        "diet_type": profile.diet_type,
        "spice_level": profile.spice_level,
        "max_minutes": profile.max_minutes,
        "cookware": _json_list(profile.cookware),
        "cuisine": profile.cuisine or "",
        "special_flags": _json_list(profile.special_flags),
        "restricted": restricted,
        "restricted_reason": targets.get("reason", ""),
        "floor_conflict": targets.get("floor_conflict", False),
    }
