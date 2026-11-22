"""一日膳食计划与采购清单（U-18）"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.db.database import get_db
from app.schemas.plan import DayPlanRequest, ShoppingListRequest
from app.services import plan
from app.services.profile import compute_targets, get_profile, profile_tags

router = APIRouter(prefix="/plan", tags=["膳食计划"])


@router.post("/day")
async def day_plan(
    payload: DayPlanRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    """按档案目标生成一日计划；免疫/忌口等硬约束在服务内过滤。"""
    profile = await get_profile(db, user_id)
    return await plan.build_day_plan(
        db,
        user_id=user_id,
        tags=profile_tags(profile),
        targets=compute_targets(profile),
        meal_count=payload.meal_count,
        day=payload.date,
        exclude_ids=payload.exclude_ids,
    )


@router.post("/shopping-list")
async def shopping_list(
    payload: ShoppingListRequest,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(current_user),
):
    """按计划内菜谱汇总采购清单，默认不列常备调料。"""
    return await plan.build_shopping_list(
        db, payload.recipe_ids, include_staples=payload.include_staples
    )
