"""收藏与反馈接口（U-P8 / U-16 / T-15）

收藏、不喜欢、做过、评分由小程序直接调 REST，不经过模型。
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import current_user
from app.db.database import get_db
from app.db.models import Recipe, RecipeFeedback, RecipeIngredient
from app.schemas.agent import FavoriteRequest
from app.services.profile import DEFAULT_USER
from app.services.recipe import recipe_nutrition, recipe_to_brief

router = APIRouter(tags=["收藏与反馈"])


async def _upsert(
    db: AsyncSession, payload: FavoriteRequest, user_id: str = DEFAULT_USER
) -> RecipeFeedback:
    row = (
        await db.execute(
            select(RecipeFeedback).where(
                RecipeFeedback.user_id == user_id,
                RecipeFeedback.recipe_id == payload.recipe_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = RecipeFeedback(user_id=user_id, recipe_id=payload.recipe_id)
        db.add(row)

    if payload.favorite is not None:
        row.favorite = payload.favorite
    if payload.disliked is not None:
        row.disliked = payload.disliked
        if payload.disliked:
            row.favorite = False
    if payload.cooked is not None:
        row.cooked = payload.cooked
    if payload.rating is not None:
        row.rating = payload.rating

    await db.flush()
    return row


@router.get("/favorites")
async def list_favorites(
    db: AsyncSession = Depends(get_db), user_id: str = Depends(current_user)
):
    rows = (
        await db.execute(select(RecipeFeedback).where(RecipeFeedback.user_id == user_id))
    ).scalars().all()
    recipe_ids = [r.recipe_id for r in rows]
    recipes = {}
    if recipe_ids:
        fetched = (
            await db.execute(
                select(Recipe)
                .options(
                    selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
                )
                .where(Recipe.id.in_(recipe_ids))
            )
        ).scalars().all()
        recipes = {r.id: r for r in fetched}

    favorites, disliked, cooked = [], [], []
    for row in rows:
        recipe = recipes.get(row.recipe_id)
        if recipe is None:
            continue
        brief = recipe_to_brief(recipe, recipe_nutrition(recipe)).model_dump()
        brief.update(
            {
                "favorite": row.favorite,
                "disliked": row.disliked,
                "cooked": row.cooked,
                "rating": row.rating,
            }
        )
        if row.favorite:
            favorites.append(brief)
        if row.disliked:
            disliked.append(brief)
        if row.cooked:
            cooked.append(brief)

    return {"favorites": favorites, "disliked": disliked, "cooked": cooked}


@router.post("/favorites")
@router.post("/feedback")
async def toggle_feedback(
    payload: FavoriteRequest,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    recipe = (await db.execute(select(Recipe).where(Recipe.id == payload.recipe_id))).scalar_one_or_none()
    if recipe is None:
        raise HTTPException(status_code=404, detail="菜谱不存在")
    row = await _upsert(db, payload, user_id)
    await db.commit()
    return {
        "ok": True,
        "recipe_id": row.recipe_id,
        "favorite": row.favorite,
        "disliked": row.disliked,
        "cooked": row.cooked,
        "rating": row.rating,
        "notice": "反馈会影响后续推荐排序，可随时取消。",
    }


@router.get("/recipes/{recipe_id}/feedback")
async def read_feedback(
    recipe_id: int,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(current_user),
):
    row = (
        await db.execute(
            select(RecipeFeedback).where(
                RecipeFeedback.user_id == user_id,
                RecipeFeedback.recipe_id == recipe_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return {"recipe_id": recipe_id, "favorite": False, "disliked": False, "cooked": False, "rating": None}
    return {
        "recipe_id": recipe_id,
        "favorite": row.favorite,
        "disliked": row.disliked,
        "cooked": row.cooked,
        "rating": row.rating,
    }
