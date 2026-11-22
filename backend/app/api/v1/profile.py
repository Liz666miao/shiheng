"""档案、目标、隐私接口（U-P3 / U-P9）"""
import json

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import orchestrator
from app.api.deps import current_user
from app.db.database import get_db
from app.db.models import CallLog, ChatSession, MealLog, RecipeFeedback, UserProfile
from app.schemas.profile import ProfileOut, ProfileUpdate, TargetDecision
from app.services.profile import (
    ALLERGEN_LABELS,
    apply_target_decision,
    bmi_of,
    compute_targets,
    get_profile,
    profile_tags,
)

router = APIRouter(tags=["档案"])


def _to_out(profile: UserProfile) -> ProfileOut:
    def loads(raw: str) -> list:
        try:
            value = json.loads(raw or "[]")
            return value if isinstance(value, list) else []
        except json.JSONDecodeError:
            return []

    return ProfileOut(
        gender=profile.gender,
        age=profile.age,
        height_cm=profile.height_cm,
        weight_kg=profile.weight_kg,
        activity=profile.activity,
        goal=profile.goal,
        allergy_codes=loads(profile.allergy_codes),
        dislikes=loads(profile.dislikes),
        diet_type=profile.diet_type,
        spice_level=profile.spice_level,
        max_minutes=profile.max_minutes,
        cookware=loads(profile.cookware),
        cuisine=profile.cuisine or "",
        special_flags=loads(profile.special_flags),
        bmi=bmi_of(profile),
        targets=compute_targets(profile),
        tags=profile_tags(profile),
        target_mode="browse" if profile.target_mode == "browse" else "auto",
        allergy_options=[
            {"code": code, "label": label} for code, label in ALLERGEN_LABELS.items()
        ],
    )


@router.get("/me/profile", response_model=ProfileOut)
async def read_profile(
    db: AsyncSession = Depends(get_db), user_id: str = Depends(current_user)
):
    return _to_out(await get_profile(db, user_id))


@router.put("/me/profile", response_model=ProfileOut)
async def update_profile(
    payload: ProfileUpdate,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    profile = await get_profile(db, user_id)
    # 目标或体重变化后，HC-4 需要重新确认
    target_changed = payload.goal != profile.goal or abs(payload.weight_kg - profile.weight_kg) > 0.01
    for field in (
        "gender", "age", "height_cm", "weight_kg", "activity", "goal",
        "diet_type", "spice_level", "max_minutes", "cuisine",
    ):
        setattr(profile, field, getattr(payload, field))
    profile.allergy_codes = json.dumps(payload.allergy_codes, ensure_ascii=False)
    profile.dislikes = json.dumps(payload.dislikes, ensure_ascii=False)
    profile.cookware = json.dumps(payload.cookware, ensure_ascii=False)
    profile.special_flags = json.dumps(payload.special_flags, ensure_ascii=False)
    if target_changed:
        profile.target_confirmed = False
    await db.flush()
    await db.commit()
    return _to_out(profile)


@router.post("/me/target-decision", response_model=ProfileOut)
async def decide_target(
    payload: TargetDecision,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """HC-4：目标触及下限时，用户选择调整目标或仅浏览通用菜谱"""
    profile = await get_profile(db, user_id)
    apply_target_decision(profile, payload.action)
    await db.flush()
    await db.commit()
    return _to_out(profile)


@router.get("/me/targets")
async def read_targets(
    db: AsyncSession = Depends(get_db), user_id: str = Depends(current_user)
):
    profile = await get_profile(db, user_id)
    return compute_targets(profile)


@router.get("/me/export")
async def export_data(
    db: AsyncSession = Depends(get_db), user_id: str = Depends(current_user)
):
    """档案与饮食记录导出（U-P9）"""
    profile = await get_profile(db, user_id)
    logs = (
        await db.execute(select(MealLog).where(MealLog.user_id == user_id))
    ).scalars().all()
    feedback = (
        await db.execute(select(RecipeFeedback).where(RecipeFeedback.user_id == user_id))
    ).scalars().all()
    return {
        "profile": _to_out(profile).model_dump(),
        "diary": [
            {
                "date": l.log_date,
                "meal_type": l.meal_type,
                "recipe_id": l.recipe_id,
                "food_name": l.food_name,
                "grams": l.grams,
                "servings": l.servings,
            }
            for l in logs
        ],
        "favorites": [
            {
                "recipe_id": f.recipe_id,
                "favorite": f.favorite,
                "disliked": f.disliked,
                "cooked": f.cooked,
                "rating": f.rating,
            }
            for f in feedback
        ],
        "notice": "以上为当前账号的档案、饮食记录及收藏反馈；不包含内部调用日志和会话检查点。", 
    }


@router.delete("/me")
async def delete_me(
    db: AsyncSession = Depends(get_db), user_id: str = Depends(current_user)
):
    """注销：删除当前用户的业务记录、调用日志和会话检查点。"""
    # 先按归属清理检查点，再删会话索引，避免失去内存状态的归属线索。
    await orchestrator.delete_user_sessions(user_id)
    counts = {}
    for model in (MealLog, RecipeFeedback, ChatSession, CallLog):
        result = await db.execute(delete(model).where(model.user_id == user_id))
        counts[model.__tablename__] = result.rowcount or 0
    result = await db.execute(delete(UserProfile).where(UserProfile.user_id == user_id))
    counts["user_profiles"] = result.rowcount or 0
    await db.commit()
    return {"deleted": counts}
