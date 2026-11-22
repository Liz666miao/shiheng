"""菜谱相关接口"""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.db.models import Recipe, Ingredient, RecipeIngredient
from app.schemas.recipe import RecipeBrief, RecipeDetail, NutritionInfo, IngredientItem
from app.services.recipe import recipe_nutrition, recipe_to_brief

router = APIRouter(prefix="/recipes", tags=["菜谱"])


@router.get("", response_model=list[RecipeBrief])
async def list_recipes(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category: str | None = None,
    cuisine: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """菜谱列表（含每份营养）"""
    stmt = (
        select(Recipe)
        .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
    )
    if category:
        stmt = stmt.where(Recipe.category == category)
    if cuisine:
        stmt = stmt.where(Recipe.cuisine == cuisine)
    stmt = stmt.order_by(Recipe.id).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(stmt)
    recipes = result.scalars().all()
    return [recipe_to_brief(r, recipe_nutrition(r)) for r in recipes]


@router.get("/{recipe_id}", response_model=RecipeDetail)
async def get_recipe(recipe_id: int, db: AsyncSession = Depends(get_db)):
    """菜谱详情"""
    stmt = (
        select(Recipe)
        .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
        .where(Recipe.id == recipe_id)
    )
    result = await db.execute(stmt)
    recipe = result.scalar_one_or_none()
    if not recipe:
        raise HTTPException(status_code=404, detail="菜谱不存在")

    ingredients = [
        IngredientItem(
            name=ri.ingredient.name,
            amount=ri.amount,
            unit=ri.unit,
        )
        for ri in recipe.ingredients
    ]
    return RecipeDetail(
        id=recipe.id,
        name=recipe.name,
        category=recipe.category,
        cuisine=recipe.cuisine,
        tags=json.loads(recipe.tags or "[]"),
        minutes=recipe.minutes,
        difficulty=recipe.difficulty,
        servings=recipe.servings,
        image_url=recipe.image_url,
        description=recipe.description,
        steps=json.loads(recipe.steps or "[]"),
        ingredients=ingredients,
    )


@router.get("/{recipe_id}/nutrition", response_model=NutritionInfo)
async def get_recipe_nutrition(recipe_id: int, db: AsyncSession = Depends(get_db)):
    """菜谱营养分析（确定性计算）"""
    stmt = (
        select(Recipe)
        .options(selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient))
        .where(Recipe.id == recipe_id)
    )
    result = await db.execute(stmt)
    recipe = result.scalar_one_or_none()
    if not recipe:
        raise HTTPException(status_code=404, detail="菜谱不存在")

    return NutritionInfo(**recipe_nutrition(recipe))
