"""饮食日志与统计接口（U-P6 / U-14 / W4）"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.db.database import get_db
from app.schemas.diary import DiaryCreate
from app.services import diary

router = APIRouter(prefix="/diary", tags=["饮食日志"])


@router.post("")
async def create_entry(
    payload: DiaryCreate,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    if not payload.recipe_id and not payload.food_name:
        raise HTTPException(status_code=400, detail="请选择菜谱或填写食物名称")

    nutrition = None
    if not payload.recipe_id and payload.food_name and payload.grams:
        nutrition = await diary.quick_nutrition_for_food(db, payload.food_name, payload.grams)

    log = await diary.add_log(
        db,
        log_date=payload.date,
        meal_type=payload.meal_type,
        recipe_id=payload.recipe_id,
        food_name=payload.food_name,
        grams=payload.grams,
        servings=payload.servings,
        nutrition=nutrition,
        idem_key=payload.idem_key,
        user_id=user_id,
    )
    await db.commit()
    return {"id": log.id, "ok": True}


@router.get("")
async def list_entries(
    start: str = Query(default_factory=lambda: date.today().isoformat()),
    end: str = Query(default_factory=lambda: date.today().isoformat()),
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    entries = await diary.list_logs(db, start, end, user_id)
    return {"entries": entries, "start": start, "end": end}


@router.get("/day")
async def day_summary(
    log_date: str = Query(default_factory=lambda: date.today().isoformat()),
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    return await diary.daily_summary(db, log_date, user_id)


@router.get("/stats")
async def stats(
    days: int = Query(7, ge=1, le=90),
    range: str = Query("", description="7 / 30 / month，为空时按 days 推断"),
    month: str = Query("", description="自然月 YYYY-MM，仅 range=month 时生效"),
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    return await diary.stats(
        db, days, user_id=user_id, range_key=range or None, month=month or None
    )


@router.delete("/{log_id}")
async def remove_entry(
    log_id: int,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    ok = await diary.delete_log(db, log_id, user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="记录不存在")
    await db.commit()
    return {"ok": True}
