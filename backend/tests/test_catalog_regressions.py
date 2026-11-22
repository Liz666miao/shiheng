"""食材库回归只使用内存 SQLite、静态种子，禁止配置文件和外网。"""
import asyncio
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
from unittest.mock import patch

import httpx
import pytest
from pydantic_settings.sources import DotEnvSettingsSource
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

with (
    patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}),
    patch.dict(os.environ, {"DATABASE_URL": "sqlite+aiosqlite:///:memory:", "DEBUG": "false"}),
    patch("loguru.logger.add"),
    patch("loguru.logger.remove"),
):
    from app.db.database import Base
    from app.db.models import Ingredient, MealLog, Recipe, RecipeFeedback, RecipeIngredient, UserProfile
    from app.services.matcher import match_by_ingredients
    from app.services.normalize import build_food_index, normalize_one
    from app.services.nutrition import NUTRIENT_KEYS, calc_nutrition
    from app.services.recipe import recipe_nutrition
    from scripts import seed_data

DATA_DIR = Path(__file__).resolve().parents[1] / "app" / "data"
NEW_FOODS = (
    "甘蔗", "茨菇", "荸荠", "茭白", "菱角", "沙葛", "粉葛", "佛手瓜", "藕带", "芥蓝",
    "儿菜", "红菜苔", "菜心", "鱼腥草", "木耳菜", "豌豆苗", "冰菜", "鲜百合", "芡实",
    "莲子", "姬松茸", "茶树菇", "海鲜菇", "杏鲍菇", "芥菜", "荠菜", "香椿", "紫苏",
)
ORIGINAL_FOOD_RECIPES = (
    "鸡胸肉炒西葫芦", "香菇蒸鸡胸肉", "番茄炒牛肉", "芹菜炒牛肉", "荷兰豆炒虾仁", "蒜蓉粉丝蒸虾仁",
    "家常炖草鱼", "清蒸鳕鱼", "葱烧大黄花鱼", "青椒炒鱿鱼", "蛤蜊豆腐汤", "蒜蓉粉丝蒸扇贝",
    "河蟹肉蒸蛋", "冬瓜虾皮汤", "芋头烧鸭", "花生炖猪蹄", "红烧鸡爪", "菠菜猪肝汤",
    "番茄炒鸭蛋", "家常卤鹌鹑蛋", "榨菜肉丝面", "青菜肉丝米粉", "白菜炒年糕", "鸡蛋煎馒头",
    "南瓜玉米面粥", "黑米红豆粥", "绿豆粥", "黄豆炖排骨", "番茄炖豆腐", "清炒豆芽",
    "茼蒿炒豆腐干", "丝瓜炒鸡蛋", "蒜薹炒肉丝", "清炒四季豆", "豌豆炒鸡蛋", "清炒莴笋",
    "竹笋炒肉片", "蒜蓉秋葵", "平菇豆腐汤", "腐竹炒木耳", "凉拌豆腐皮", "松子玉米",
    "西兰花炒鸡胸肉", "山药小米粥", "银耳雪梨羹", "香蕉燕麦酸奶杯", "苹果核桃酸奶杯", "奶酪鸡蛋三明治",
)


def catalog():
    return tuple(json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
                 for name in ("ingredients.json", "recipes.json"))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    original_connect = sqlite3.connect

    def connect(database, *args, **kwargs):
        assert str(database) == ":memory:", "食材库测试禁止打开文件数据库"
        return original_connect(database, *args, **kwargs)

    def no_network(*args, **kwargs):
        pytest.fail("食材库测试禁止联网")

    async def no_async_network(*args, **kwargs):
        no_network()

    monkeypatch.setattr(sqlite3, "connect", connect)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", connect)
    monkeypatch.setattr(DotEnvSettingsSource, "_read_env_files", lambda self: {})
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(httpx.Client, "send", no_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_async_network)


@pytest.fixture
def run_catalog(monkeypatch):
    def run(scenario, seed=True):
        async def execute():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async def initialize():
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setattr(seed_data, "engine", engine)
            monkeypatch.setattr(seed_data, "AsyncSessionLocal", factory)
            monkeypatch.setattr(seed_data, "init_db", initialize)
            try:
                await initialize()
                if seed:
                    await seed_data.seed()
                await scenario(factory)
            finally:
                await engine.dispose()
        asyncio.run(execute())
    return run


def test_catalog_names_references_and_nutrition_provenance():
    foods, recipes = catalog()
    names = {food["name"] for food in foods}
    assert len(names) == len(foods) and set(NEW_FOODS) <= names
    assert len({recipe["name"] for recipe in recipes}) == len(recipes)
    new = {food["name"]: food for food in foods if food["name"] in NEW_FOODS}
    all_labels = {}
    for food in foods:
        for label in [food["name"], *food.get("aliases", [])]:
            all_labels.setdefault(label, set()).add(food["name"])
    for food in new.values():
        assert food["source"] and len(food["source"]) <= 100
        assert 0 < food["edible_rate"] <= 1
        for label in [food["name"], *food["aliases"]]:
            assert all_labels[label] == {food["name"]}, f"别名冲突：{label}"
        for key in NUTRIENT_KEYS:
            value = food[key]
            assert value is None or (not isinstance(value, bool) and math.isfinite(value) and value >= 0)
        if "营养待核验" in food["source"]:
            assert all(food[key] is None for key in NUTRIENT_KEYS)
    for recipe in recipes:
        assert recipe["ingredients"] and recipe["steps"]
        assert recipe["servings"] > 0 and recipe["minutes"] > 0
        for entry in recipe["ingredients"]:
            assert entry["name"] in names
            assert math.isfinite(entry["amount"]) and entry["amount"] > 0
    for name in NEW_FOODS:
        related = [r for r in recipes if any(i["name"] == name for i in r["ingredients"])]
        assert related, f"食材没有对应菜谱：{name}"
        if name in ("甘蔗", "茨菇"):
            assert len(related) >= 3
    for recipe in recipes:
        if any(i["name"] == "甘蔗" for i in recipe["ingredients"]):
            text = recipe["description"] + "".join(recipe["steps"])
            assert "弃渣" in text and "糖分" in text and "霉变" in text
            assert "低糖" not in recipe["tags"]


@pytest.mark.parametrize("name", NEW_FOODS)
def test_every_new_ingredient_and_alias_has_real_matches(run_catalog, name):
    async def scenario(factory):
        async with factory() as db:
            index, _ = await build_food_index(db)
            food = index[name]
            for label in [name, *json.loads(food.aliases)]:
                item = normalize_one({"name": label, "grams": 100}, index)
                assert item["name"] == name and item["food_id"] == food.id
                assert item["status"] == "resolved"
            result = await match_by_ingredients(db, [{"name": name, "amount": 0, "unit": "适量"}], {}, top_k=100)
            assert not result["unresolved"]
            assert any(name in match["have"] for match in result["matches"])
            assert all(match["coverage"] > 0 for match in result["matches"])
    run_catalog(scenario)


def test_requested_mix_aliases_unknown_and_nutrition(run_catalog):
    async def scenario(factory):
        async with factory() as db:
            result = await match_by_ingredients(db, [{"name": n} for n in ("羊肉", "牛肉", "甘蔗")], {}, top_k=8)
            assert not result["unresolved"]
            match = next(m for m in result["matches"] if m["recipe"].name == "甘蔗羊肉汤")
            assert {"甘蔗", "羊肉"} <= set(match["have"])
            sugar = await match_by_ingredients(db, [{"name": "竹蔗"}], {}, top_k=100)
            assert all("甘蔗" in m["have"] for m in sugar["matches"])
            assert len(sugar["matches"]) >= 3
            unknown = await match_by_ingredients(db, [{"name": "山慈菇"}], {})
            assert len(unknown["unresolved"]) == 1 and not unknown["matches"]
            mixed = await match_by_ingredients(db, [{"name": "慈姑"}, {"name": "不存在的食材"}], {}, top_k=100)
            assert [i["name"] for i in mixed["unresolved"]] == ["不存在的食材"]
            assert all("茨菇" in m["have"] for m in mixed["matches"])
            index, _ = await build_food_index(db)
            food = index["甘蔗"]
            nutrition = calc_nutrition([{"name": "甘蔗", "amount": 100, "unit": "g"}], nutrition_db={
                "甘蔗": {key: getattr(food, key) for key in NUTRIENT_KEYS},
            })
            assert all(nutrition[key] is None for key in NUTRIENT_KEYS)
            assert nutrition["coverage"] == 0 and nutrition["warnings"]
            partial = recipe_nutrition(match["recipe"])
            assert partial["coverage"] < 1 and any("甘蔗" in w for w in partial["warnings"])
    run_catalog(scenario)


@pytest.mark.parametrize("name,kj,protein,fat,carbs,sodium", [
    ("茨菇", 411, 4.6, 0.2, 19.9, 39.1),
    ("荸荠", 259, 1.2, 0.2, 14.2, 15.7),
    ("茭白", 111, 1.2, 0.2, 5.9, 5.8),
    ("菱角", 429, 4.5, 0.1, 21.4, 5.8),
])
def test_verified_values_use_peeled_weight_and_keep_missing_fiber(name, kj, protein, fat, carbs, sodium):
    foods, _ = catalog()
    food = next(f for f in foods if f["name"] == name)
    assert food["kcal"] == round(kj / 4.184, 1)
    assert [food[k] for k in ("protein", "fat", "carbs", "sodium")] == [protein, fat, carbs, sodium]
    result = calc_nutrition([{"name": name, "amount": 100, "unit": "g"}], nutrition_db={name: food})
    assert result["kcal"] == food["kcal"]
    assert result["fiber"] is None and result["coverage"] == 0
    assert "nlc.chinanutri.cn" in food["source"]


def test_new_recipes_still_respect_filters(run_catalog):
    async def scenario(factory):
        async with factory() as db:
            rows = [{"name": n} for n in ("甘蔗", "羊肉", "茨菇", "香椿", "鸡蛋")]
            unrestricted = await match_by_ingredients(db, rows, {}, top_k=100)
            assert any(m["recipe"].name == "甘蔗羊肉汤" for m in unrestricted["matches"])
            filtered = await match_by_ingredients(db, rows, {"allergen_codes": ["egg"], "diet_type": "vegan", "cookware": ["炒锅"]}, top_k=100)
            assert filtered["matches"]
            for match in filtered["matches"]:
                ingredients = {i.ingredient.name for i in match["recipe"].ingredients}
                assert not ingredients.intersection({"羊肉", "鸡腿肉", "鸡蛋", "排骨", "五花肉"})
                assert set(json.loads(match["recipe"].cookware)) <= {"炒锅"}
            quick = await match_by_ingredients(db, [{"name": "甘蔗"}], {}, max_minutes=15)
            assert all(m["recipe"].minutes <= 15 for m in quick["matches"])
    run_catalog(scenario)


def test_incremental_seed_preserves_user_rows_ids_and_admin_edits(run_catalog):
    async def scenario(factory):
        async with factory() as db:
            food = Ingredient(name="甘蔗", aliases='["我的别名"]', kcal=42, source="用户维护")
            dish = Recipe(name="番茄炒蛋", description="后台已编辑", cookware='["蒸锅", "炒锅"]', ingredients=[])
            db.add_all([food, dish, UserProfile(user_id="catalog-user", weight_kg=61)])
            await db.flush()
            db.add_all([
                RecipeFeedback(user_id="catalog-user", recipe_id=dish.id, favorite=True),
                MealLog(user_id="catalog-user", log_date="2026-11-21", meal_type="dinner", recipe_id=dish.id, nutrition_json='{"kcal":123}'),
            ])
            await db.commit()
            ids = (food.id, dish.id)
        await seed_data.seed()
        async with factory() as db:
            counts = [await db.scalar(select(func.count()).select_from(model)) for model in (Ingredient, Recipe, RecipeIngredient)]
            ingredient_ids = dict((await db.execute(select(Ingredient.name, Ingredient.id))).all())
            recipe_ids = dict((await db.execute(select(Recipe.name, Recipe.id))).all())
        await seed_data.seed()
        async with factory() as db:
            assert counts == [await db.scalar(select(func.count()).select_from(model)) for model in (Ingredient, Recipe, RecipeIngredient)]
            assert ingredient_ids == dict((await db.execute(select(Ingredient.name, Ingredient.id))).all())
            assert recipe_ids == dict((await db.execute(select(Recipe.name, Recipe.id))).all())
            food, dish = await db.get(Ingredient, ids[0]), await db.get(Recipe, ids[1])
            assert food.kcal == 42 and food.source == "用户维护" and json.loads(food.aliases) == ["我的别名"]
            assert dish.description == "后台已编辑" and json.loads(dish.cookware) == ["蒸锅", "炒锅"]
            assert await db.scalar(select(UserProfile.weight_kg)) == 61
            assert await db.scalar(select(RecipeFeedback.favorite)) is True
            assert await db.scalar(select(MealLog.nutrition_json)) == '{"kcal":123}'
    run_catalog(scenario, seed=False)


def test_missing_reference_rolls_back_entire_increment(run_catalog, tmp_path, monkeypatch):
    (tmp_path / "ingredients.json").write_text(json.dumps([{"name": "新测试食材"}]), encoding="utf-8")
    (tmp_path / "recipes.json").write_text(json.dumps([
        {"name": "完整的测试菜", "ingredients": [{"name": "新测试食材", "amount": 100}]},
        {"name": "错误的测试菜", "ingredients": [{"name": "未收录", "amount": 100}]},
    ]), encoding="utf-8")
    monkeypatch.setattr(seed_data, "DATA_DIR", tmp_path)

    async def scenario(factory):
        async with factory() as db:
            db.add(UserProfile(user_id="preserve-me"))
            await db.commit()
        with pytest.raises(ValueError, match="未收录"):
            await seed_data.seed()
        async with factory() as db:
            for model in (Ingredient, Recipe, RecipeIngredient):
                assert await db.scalar(select(func.count()).select_from(model)) == 0
            assert await db.scalar(select(UserProfile.user_id)) == "preserve-me"
    run_catalog(scenario, seed=False)


def test_original_food_recipe_batch_has_complete_existing_references():
    from app.services.cookware import COOKWARE_OPTIONS

    foods, recipes = catalog()
    original_names = {food["name"] for food in foods[:157]}
    by_name = {recipe["name"]: recipe for recipe in recipes}
    assert len(ORIGINAL_FOOD_RECIPES) == 48
    assert set(ORIGINAL_FOOD_RECIPES) <= by_name.keys()
    before = {entry["name"] for recipe in recipes if recipe["name"] not in ORIGINAL_FOOD_RECIPES
              for entry in recipe["ingredients"]}
    covered = set()
    for name in ORIGINAL_FOOD_RECIPES:
        recipe = by_name[name]
        assert recipe["description"] and len(recipe["steps"]) >= 3
        assert recipe["category"] in {"家常菜", "汤羹", "主食", "凉菜"}
        assert 1 <= recipe["servings"] <= 6 and recipe["minutes"] > 0
        assert recipe["cookware"] and set(recipe["cookware"]) <= set(COOKWARE_OPTIONS)
        entries = recipe["ingredients"]
        names = {entry["name"] for entry in entries}
        assert len(names) == len(entries) and names <= original_names
        assert all(entry["unit"] == "g" and math.isfinite(entry["amount"]) and entry["amount"] > 0 for entry in entries)
        covered |= names
    assert len(covered - before) >= 30
    for name in ("鸡胸肉", "牛肉", "虾仁", "豆腐"):
        assert sum(any(entry["name"] == name for entry in by_name[r]["ingredients"])
                   for r in ORIGINAL_FOOD_RECIPES) >= 2


@pytest.mark.parametrize("names,recipe_name", [
    (("鸡胸肉", "西葫芦"), "鸡胸肉炒西葫芦"),
    (("鸡胸肉", "香菇"), "香菇蒸鸡胸肉"),
    (("牛肉", "芹菜"), "芹菜炒牛肉"),
    (("虾仁", "荷兰豆"), "荷兰豆炒虾仁"),
    (("鳕鱼",), "清蒸鳕鱼"),
    (("鱿鱼", "青椒"), "青椒炒鱿鱼"),
    (("馒头", "鸡蛋"), "鸡蛋煎馒头"),
    (("鹌鹑蛋",), "家常卤鹌鹑蛋"),
    (("黑米", "赤小豆", "大米"), "黑米红豆粥"),
    (("腐竹", "木耳"), "腐竹炒木耳"),
    (("四季豆",), "清炒四季豆"),
    (("银耳", "梨"), "银耳雪梨羹"),
    (("面包", "奶酪", "鸡蛋"), "奶酪鸡蛋三明治"),
])
def test_original_foods_find_additional_recipes_in_first_page(run_catalog, names, recipe_name):
    async def scenario(factory):
        async with factory() as db:
            result = await match_by_ingredients(db, [{"name": name} for name in names], {}, top_k=8)
            assert not result["unresolved"]
            match = next(m for m in result["matches"] if m["recipe"].name == recipe_name)
            assert match["coverage"] > 0
            nutrition = recipe_nutrition(match["recipe"])
            assert all(nutrition[k] is None or (math.isfinite(nutrition[k]) and nutrition[k] >= 0)
                       for k in NUTRIENT_KEYS)
    run_catalog(scenario)


@pytest.mark.parametrize("allergen,recipe_name,names", [
    ("fish", "清蒸鳕鱼", ("鳕鱼",)),
    ("mollusk", "蒜蓉粉丝蒸扇贝", ("扇贝", "粉丝")),
    ("crustacean", "河蟹肉蒸蛋", ("河蟹", "鸡蛋")),
    ("egg", "鸡蛋煎馒头", ("馒头", "鸡蛋")),
    ("milk", "奶酪鸡蛋三明治", ("面包", "奶酪", "鸡蛋")),
    ("treenut", "松子玉米", ("松子", "玉米")),
    ("peanut", "花生炖猪蹄", ("花生", "猪蹄")),
    ("soy", "腐竹炒木耳", ("腐竹", "木耳")),
    ("gluten", "榨菜肉丝面", ("榨菜", "猪瘦肉", "面条")),
])
def test_original_food_recipe_additions_respect_allergens(run_catalog, allergen, recipe_name, names):
    async def scenario(factory):
        async with factory() as db:
            rows = [{"name": name} for name in names]
            unrestricted = await match_by_ingredients(db, rows, {}, top_k=200)
            assert recipe_name in {m["recipe"].name for m in unrestricted["matches"]}
            filtered = await match_by_ingredients(db, rows, {"allergen_codes": [allergen]}, top_k=200)
            assert recipe_name not in {m["recipe"].name for m in filtered["matches"]}
            for match in filtered["matches"]:
                assert all(allergen not in json.loads(entry.ingredient.allergen_codes)
                           for entry in match["recipe"].ingredients)
    run_catalog(scenario)


def test_original_food_recipe_additions_respect_cookware_and_time(run_catalog):
    async def scenario(factory):
        async with factory() as db:
            rows = [{"name": "香菇"}, {"name": "鸡胸肉"}]
            unrestricted = await match_by_ingredients(db, rows, {}, top_k=200)
            assert "香菇蒸鸡胸肉" in {m["recipe"].name for m in unrestricted["matches"]}
            limited = await match_by_ingredients(db, rows, {"cookware": ["炒锅"]}, top_k=200)
            assert "香菇蒸鸡胸肉" not in {m["recipe"].name for m in limited["matches"]}
            for match in limited["matches"]:
                assert set(json.loads(match["recipe"].cookware)) <= {"炒锅"}
            beans = [{"name": "黄豆"}, {"name": "排骨"}]
            unrestricted = await match_by_ingredients(db, beans, {}, top_k=200)
            assert "黄豆炖排骨" in {m["recipe"].name for m in unrestricted["matches"]}
            quick = await match_by_ingredients(db, beans, {}, max_minutes=60, top_k=200)
            assert "黄豆炖排骨" not in {m["recipe"].name for m in quick["matches"]}
            assert all(m["recipe"].minutes <= 60 for m in quick["matches"])
    run_catalog(scenario)
