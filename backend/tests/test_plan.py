"""U-18 一日膳食计划与采购清单测试"""
import asyncio
import json
import os
import sqlite3
from unittest.mock import patch

import pytest
from pydantic_settings.sources import DotEnvSettingsSource
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

with (
    patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}),
    patch.dict(os.environ, {
        "DATABASE_URL": "sqlite+aiosqlite://",
        "DEBUG": "false", "DOUBAO_API_KEY": "", "SILICONFLOW_API_KEY": "",
    }),
    patch("loguru.logger.add"),
    patch("loguru.logger.remove"),
):
    from app.db.database import Base
    from app.db.models import Ingredient, Recipe, RecipeIngredient
    from app.services import config_store, embedding, plan


def _ingredient(name, kcal=50.0, protein=2.0, fat=1.0, carbs=5.0, fiber=1.0, sodium=10.0, allergens=None):
    return Ingredient(
        name=name, aliases="[]", kcal=kcal, protein=protein, fat=fat, carbs=carbs,
        fiber=fiber, sodium=sodium, edible_rate=1.0,
        allergen_codes=json.dumps(allergens or []), source="test",
    )


def _recipe(name, category, ingredients, minutes=20, tags=None):
    recipe = Recipe(
        name=name, category=category, cuisine="家常", tags=json.dumps(tags or []),
        steps="[]", minutes=minutes, difficulty="简单", servings=2,
        cookware="[]", image_url="", description="",
    )
    recipe.ingredients = [
        RecipeIngredient(ingredient=ingredient, amount=amount, unit=unit)
        for ingredient, amount, unit in ingredients
    ]
    return recipe


@pytest.fixture
def session_factory(monkeypatch):
    async def no_rank(*args, **kwargs):
        return None

    monkeypatch.setattr(embedding, "available", lambda: False)
    monkeypatch.setattr(embedding, "rank_by_similarity", no_rank)
    monkeypatch.setattr(sqlite3, "connect", sqlite3.connect)
    monkeypatch.setattr(config_store, "_cache", {})

    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def seed():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            tomato = _ingredient("番茄", kcal=18, protein=0.9, fat=0.2, carbs=3.9, fiber=1.2, sodium=5)
            egg = _ingredient("鸡蛋", kcal=144, protein=13.3, fat=8.8, carbs=2.8, fiber=0, sodium=131, allergens=["egg"])
            noodle = _ingredient("面条", kcal=348, protein=10.3, fat=0.6, carbs=74, fiber=0.8, sodium=5, allergens=["gluten"])
            chicken = _ingredient("鸡胸肉", kcal=133, protein=19.4, fat=5, carbs=2.5, fiber=0, sodium=63)
            salt = _ingredient("盐", kcal=0, protein=0, fat=0, carbs=0, fiber=0, sodium=39000)
            db.add_all([tomato, egg, noodle, chicken, salt])
            await db.flush()
            db.add_all([
                _recipe("番茄鸡蛋面", "主食", [(noodle, 100, "g"), (egg, 50, "g"), (tomato, 100, "g"), (salt, 2, "g")], 15, ["清淡", "早餐"]),
                _recipe("清炒鸡胸", "家常菜", [(chicken, 150, "g"), (salt, 0, "适量")], 20, ["清淡"]),
                _recipe("番茄鸡胸", "家常菜", [(tomato, 200, "g"), (chicken, 100, "g"), (salt, 0, "适量")], 25),
                _recipe("番茄汤", "汤羹", [(tomato, 150, "g"), (salt, 0, "少许")], 10, ["清淡"]),
            ])
            await db.commit()
        return factory

    factory = asyncio.run(seed())
    yield factory
    asyncio.run(engine.dispose())


def test_day_plan_respects_allergen_and_sums_nutrition(session_factory):
    tags = {
        "allergen_codes": ["egg"], "dislikes": [], "diet_type": "normal",
        "cookware": [], "max_minutes": 45, "cuisine": "",
    }
    targets = {"kcal": 1800, "protein_g": 90, "fat_g": 55, "carbs_g": 240, "fiber_g": 25, "restricted": False}

    async def run():
        async with session_factory() as db:
            return await plan.build_day_plan(db, "local", tags, targets, meal_count=3)

    result = asyncio.run(run())
    names = [meal["recipe"]["name"] for meal in result["meals"]]
    assert len(result["meals"]) == 3
    assert len(set(names)) == 3
    assert "番茄鸡蛋面" not in names  # 含鸡蛋，必须被硬约束排除
    expected_kcal = round(sum(meal["nutrition"]["kcal"] for meal in result["meals"]), 1)
    assert result["totals"]["kcal"] == expected_kcal
    assert result["compare"]["ratios"]["kcal"] is not None
    assert result["ai_generated"] is False
    assert all(meal["fit"] is not None for meal in result["meals"])


def test_day_plan_rotation_excludes_previous(session_factory):
    tags = {"allergen_codes": [], "dislikes": [], "diet_type": "normal", "cookware": [], "max_minutes": 45, "cuisine": ""}
    targets = {"kcal": 1800, "protein_g": 90, "fat_g": 55, "carbs_g": 240, "fiber_g": 25, "restricted": False}

    async def run():
        async with session_factory() as db:
            first = await plan.build_day_plan(db, "local", tags, targets, meal_count=3)
            excluded = [meal["recipe"]["id"] for meal in first["meals"]]
            second = await plan.build_day_plan(
                db, "local", tags, targets, meal_count=3, exclude_ids=excluded
            )
            return first, second

    first, second = asyncio.run(run())
    first_ids = {meal["recipe"]["id"] for meal in first["meals"]}
    second_ids = {meal["recipe"]["id"] for meal in second["meals"]}
    assert first_ids & second_ids == set()


def test_shopping_list_aggregates_and_skips_staples(session_factory):
    async def run():
        async with session_factory() as db:
            rows = await plan.build_shopping_list(db, [1, 2, 3])
            with_staples = await plan.build_shopping_list(db, [1, 2, 3], include_staples=True)
            return rows, with_staples

    result, with_staples = asyncio.run(run())

    tomato = next(item for item in result["items"] if item["name"] == "番茄")
    assert tomato["amount"] == 300.0
    assert sorted(tomato["recipes"]) == ["番茄鸡胸", "番茄鸡蛋面"]
    assert "盐" not in [item["name"] for item in result["items"]]
    assert "盐" in result["staples"]

    salt = next(item for item in with_staples["items"] if item["name"] == "盐")
    assert salt["assumed"] is True
    assert salt["display"] == "2g + 适量"
    assert result["total"] == len(result["items"])
