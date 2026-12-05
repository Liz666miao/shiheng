"""服务回归：仅使用内存 SQLite，拒绝真实数据库和联网模型调用。"""
import asyncio
from datetime import date
import json
import sqlite3
import socket

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.database import Base
from app.db.models import Ingredient, MealLog, Recipe, RecipeFeedback, RecipeIngredient
from app.schemas.recipe import RecommendRequest
from app.services import config_store, diary, embedding, normalize, recipe, targets
from app.services.nutrition import (
    MAX_INGREDIENT_GRAMS, NUTRIENT_KEYS, calc_nutrition, to_grams,
)
from app.services.verify import verify_numbers


@pytest.fixture(autouse=True)
def isolated_services(monkeypatch):
    original_connect = sqlite3.connect

    def memory_only(database, *args, **kwargs):
        assert str(database) == ":memory:", "回归测试禁止打开真实数据库"
        return original_connect(database, *args, **kwargs)

    def no_network(*args, **kwargs):
        raise AssertionError("回归测试禁止联网")

    async def no_async_network(*args, **kwargs):
        raise AssertionError("回归测试禁止联网")

    monkeypatch.setattr(sqlite3, "connect", memory_only)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", memory_only)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(httpx.Client, "send", no_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_async_network)
    monkeypatch.setattr(embedding, "available", lambda: False)
    monkeypatch.setattr(config_store, "_cache", {})


def run_in_memory(scenario):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                await scenario(db)
        finally:
            await engine.dispose()

    asyncio.run(run())


def complete_nutrition(**overrides):
    return {**dict.fromkeys(NUTRIENT_KEYS, 0), "kcal": 100, "edible_rate": 1, **overrides}


def make_recipe(name="测试菜", **nutrients):
    food = Ingredient(name=name + "食材", **complete_nutrition(**nutrients))
    dish = Recipe(
        name=name, category="家常菜", minutes=20, servings=2, tags="[]", cookware="[]",
        ingredients=[RecipeIngredient(ingredient=food, amount=100, unit="g")],
    )
    return dish, food


def test_grams_priority_server_resolution_and_zero():
    food = Ingredient(id=7, name="番茄")
    index = {"番茄": food, "西红柿": food}
    item = normalize.normalize_one(
        {"name": "西红柿", "grams": "123.45", "amount": "bad", "unit": "kg",
         "food_id": 999, "status": "unresolved"}, index,
    )
    assert (item["name"], item["food_id"], item["status"]) == ("番茄", 7, "resolved")
    assert item["grams"] == item["amount"] == 123.45
    assert item["unit"] == "g" and item["assumed"] is False
    unknown = normalize.normalize_one(
        {"name": "未知", "grams": 50, "food_id": 7, "status": "resolved"}, index,
    )
    assert unknown["food_id"] is None and unknown["status"] == "unresolved"
    zero = normalize.normalize_one({"name": "番茄", "grams": 0, "amount": 200}, index)
    result = calc_nutrition(normalize.to_calc_input([zero]), nutrition_db={"番茄": complete_nutrition()})
    assert zero["grams"] == 0 and result["kcal"] == 0


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), -float("inf"), True, "bad", MAX_INGREDIENT_GRAMS + 1])
def test_invalid_grams_rejected_at_each_boundary(value):
    raw = {"name": "A", "grams": value}
    with pytest.raises(ValueError):
        normalize.normalize_one(raw, {})
    with pytest.raises(ValueError):
        normalize.to_calc_input([raw])
    with pytest.raises(ValueError):
        calc_nutrition([raw])


@pytest.mark.parametrize("amount,unit", [(-1, "g"), (True, "g"), (float("nan"), "g"), (101, "kg")])
def test_invalid_amount_rejected_after_unit_conversion(amount, unit):
    with pytest.raises(ValueError):
        normalize.normalize_one({"name": "A", "amount": amount, "unit": unit}, {})
    with pytest.raises(ValueError):
        calc_nutrition([{"name": "A", "amount": amount, "unit": unit}])


def test_embedded_amount_and_existing_unit_table():
    item = normalize.normalize_one({"name": "鸡蛋3个"}, {"鸡蛋": Ingredient(id=1, name="鸡蛋")})
    assert item["grams"] == 150 and item["status"] == "resolved"
    assert to_grams(2, "汤匙") == (30, False)
    assert to_grams(0.5, "kg") == (500, False)
    with pytest.raises(ValueError):
        normalize.normalize_one({"name": "鸡蛋-3g"}, {})


def test_counting_units_and_alias_normalize():
    # 「1 颗娃娃菜」不能按 1 克算，「1 小捆粉丝」同理
    assert to_grams(1, "颗", "娃娃菜") == (300, False)
    assert to_grams(1, "颗") == (100, False)
    assert to_grams(1, "小捆") == (50, False)
    fans = Ingredient(id=1, name="粉丝", aliases='["龙口粉丝","粉条"]')
    index = {"粉丝": fans, "龙口粉丝": fans, "粉条": fans}
    item = normalize.normalize_one({"name": "龙口粉丝", "amount": 1, "unit": "小捆"}, index)
    assert item["name"] == "粉丝" and item["grams"] == 50 and item["status"] == "resolved"


def test_assumed_survives_roundtrip_and_unresolved_items():
    index = {"盐": Ingredient(id=1, name="盐")}
    known, unknown = normalize.normalize_items([{"name": "盐"}, {"name": "未知"}], index)
    assert known["grams"] == 2 and unknown["grams"] == 5
    assert known["status"] == "assumed" and unknown["status"] == "unresolved"
    items = normalize.normalize_items([known, unknown], index)
    assert len(normalize.assumed_items(items)) == 2
    result = calc_nutrition(normalize.to_calc_input(items), nutrition_db={"盐": complete_nutrition(kcal=0)})
    assert result["coverage"] == 0.286
    assert sum("估算" in warning for warning in result["warnings"]) == 2
    # 兼容 HC-2 仅保留 status 的旧回传。
    assert normalize.normalize_one({"name": "盐", "grams": 2, "status": "assumed"}, index)["assumed"]


def test_hc2_without_food_id_keeps_missing_and_ignored_mass():
    inputs = normalize.to_calc_input([
        {"name": "A", "grams": 100, "status": "resolved"},
        {"name": "未知", "grams": 50, "status": "unresolved"},
        {"name": "A", "grams": 50, "status": "ignored"},
    ])
    assert len(inputs) == 3
    result = calc_nutrition(inputs, nutrition_db={"A": complete_nutrition()})
    assert result["kcal"] == 100 and result["coverage"] == 0.5
    assert any("未知" in warning for warning in result["warnings"])
    assert any("已忽略" in warning for warning in result["warnings"])
    ignored = normalize.normalize_one(
        {"name": "A", "grams": 50, "status": "ignored"}, {"A": Ingredient(id=1, name="A")},
    )
    assert ignored["status"] == "ignored" and ignored["grams"] == 50


def test_partial_nutrition_counts_only_complete_mass():
    result = calc_nutrition(
        [{"name": "A", "amount": 100}, {"name": "B", "amount": 50}, {"name": "未知", "amount": 50}],
        nutrition_db={"A": complete_nutrition(), "B": complete_nutrition(protein=None, sodium=None)},
    )
    assert result["coverage"] == 0.5
    assert result["kcal"] == 150 and result["protein"] == 0
    assert any("protein, sodium" in warning for warning in result["warnings"])


@pytest.mark.parametrize("entry", [{}, dict.fromkeys(NUTRIENT_KEYS)])
def test_all_missing_is_none_not_zero(entry):
    result = calc_nutrition([{"name": "A", "amount": 100}], nutrition_db={"A": entry})
    assert all(result[key] is None for key in NUTRIENT_KEYS)
    assert result["coverage"] == 0 and result["warnings"]


def test_zero_nutrients_and_decimal_accumulation():
    result = calc_nutrition(
        [{"name": "A", "amount": 100}] * 3,
        nutrition_db={"A": complete_nutrition(kcal=0.15)},
    )
    assert result["kcal"] == 0.5  # Decimal(0.45) 按 half-up，而非浮点的 0.44999...
    assert result["protein"] == 0 and result["coverage"] == 1 and not result["warnings"]


@pytest.mark.parametrize("servings", [0, -1, True, float("nan"), float("inf")])
def test_invalid_servings_rejected(servings):
    with pytest.raises(ValueError):
        calc_nutrition([], servings)


def test_zero_target_ratios_and_missing_values():
    compared = targets.compare_with_targets({"kcal": 0, "protein": None}, {"kcal": 2000, "protein_g": 60})
    assert compared["ratios"]["kcal"] == 0 and compared["ratios"]["protein"] is None
    assert targets.compare_with_targets({"kcal": 0}, {"kcal": 0})["ratios"]["kcal"] is None
    assert targets.compare_with_targets({"kcal": 0}, {"kcal": 2000, "restricted": True})["ratios"]["kcal"] is None
    assert targets.nutrition_fit({"kcal": 0}, {"kcal": 2000}) == 0
    assert diary._ratio(0, 2000) == 0 and diary._ratio(None, 2000) is None


def test_recipe_snapshot_is_authoritative_and_stable():
    async def scenario(db):
        dish, food = make_recipe(protein=20, sodium=None)
        db.add(dish)
        await db.flush()
        log = await diary.add_log(db, "2026-01-01", "lunch", recipe_id=dish.id,
                                  servings=1.5, nutrition={"kcal": 9999}, user_id="alice")
        snapshot = json.loads(log.nutrition_json)
        assert snapshot["kcal"] == 50 and snapshot["sodium"] is None and snapshot["fat"] == 0
        food.kcal = 900
        dish.ingredients[0].amount = 200
        dish.servings = 1
        dish.name = "修改后的菜"
        await db.flush()
        logs = await diary.list_logs(db, "2026-01-01", "2026-01-01", "alice")
        assert logs[0]["nutrition"]["kcal"] == 75
        assert logs[0]["nutrition"]["protein"] == 15
        assert logs[0]["food_name"] == "测试菜"
        assert diary._entry_nutrition(log, {}) == logs[0]["nutrition"]
        assert await diary.list_logs(db, "2026-01-01", "2026-01-01", "bob") == []

    run_in_memory(scenario)


@pytest.mark.parametrize("snapshot", ["", "{}", "null", "[]", "broken", '{"kcal": "bad"}', '{"kcal": NaN}'])
def test_legacy_empty_or_invalid_snapshot_falls_back(snapshot):
    dish, _ = make_recipe()
    dish.id = 1
    log = MealLog(recipe_id=1, servings=2, nutrition_json=snapshot)
    assert diary._entry_nutrition(log, {1: dish})["kcal"] == 100
    assert diary._entry_nutrition(log, {})["kcal"] is None


@pytest.mark.parametrize("value", [0, None])
def test_explicit_snapshot_zero_or_none_does_not_recompute(value):
    dish, _ = make_recipe()
    dish.id = 1
    log = MealLog(recipe_id=1, servings=2, nutrition_json=json.dumps({"kcal": value}))
    assert diary._entry_nutrition(log, {1: dish})["kcal"] == value


def test_recipe_snapshot_rejects_missing_recipe():
    async def scenario(db):
        with pytest.raises(ValueError, match="菜谱不存在"):
            await diary.add_log(db, "2026-01-01", "lunch", recipe_id=404, nutrition={"kcal": 99})
        assert list((await db.execute(select(MealLog))).scalars()) == []

    run_in_memory(scenario)


def test_idempotency_scopes_external_keys_and_legacy_local():
    async def scenario(db):
        async def add(user, key, **kwargs):
            return await diary.add_log(db, "2026-01-01", "lunch", user_id=user, idem_key=key, **kwargs)

        alice = await add("alice", "shared", nutrition={"kcal": 0})
        repeat = await add("alice", "shared", nutrition={"kcal": 500})
        bob = await add("bob", "shared")
        assert repeat.id == alice.id and bob.id != alice.id
        assert json.loads(repeat.nutrition_json)["kcal"] == 0
        assert alice.idem_key != bob.idem_key and alice.idem_key != "shared"
        assert (await add("alice", bob.idem_key)).id not in (alice.id, bob.id)
        # 外部输入即便等于本用户的内部存储 key，也不能当成旧明文 key 复用。
        local = await add("local", "new")
        assert (await add("local", local.idem_key)).id != local.id
        colon_a, colon_b = await add("a:b", "c"), await add("a", "b:c")
        assert colon_a.id != colon_b.id
        assert len((await add("alice", "x" * 1000)).idem_key) <= 120
        legacy = MealLog(user_id="local", log_date="2026-01-01", meal_type="lunch", idem_key="legacy")
        other_legacy = MealLog(user_id="bob", log_date="2026-01-01", meal_type="lunch", idem_key="old-bob")
        db.add_all([legacy, other_legacy])
        await db.flush()
        assert (await add("local", "legacy")).id == legacy.id
        assert legacy.idem_key == "legacy"  # 不改旧数据
        assert (await add("bob", "legacy")).id != legacy.id
        assert (await add("local", "old-bob")).id != other_legacy.id
        assert (await add("alice", "")).id != (await add("alice", "")).id

    run_in_memory(scenario)


def test_feedback_is_per_user_in_search_and_recommendations():
    async def scenario(db):
        first, _ = make_recipe("第一道")
        second, _ = make_recipe("第二道")
        db.add_all([first, second])
        await db.flush()
        db.add_all([
            RecipeFeedback(user_id="alice", recipe_id=first.id, disliked=True),
            RecipeFeedback(user_id="bob", recipe_id=first.id, favorite=True),
            RecipeFeedback(user_id="local", recipe_id=second.id, favorite=True),
        ])
        await db.flush()
        async def ranked(user):
            return await recipe.search_scored(db, {}, top_k=2, user_id=user)

        alice, bob, cold = await ranked("alice"), await ranked("bob"), await ranked("new")
        assert alice[0]["recipe"].id == second.id and bob[0]["recipe"].id == first.id
        assert next(x for x in alice if x["recipe"].id == first.id)["score_parts"]["feedback"] == -2
        assert all(x["score_parts"]["feedback"] == 0 for x in cold)
        default = await recipe.search_scored(db, {}, top_k=2)
        assert default[0]["recipe"].id == second.id
        repeated = await ranked("alice")
        assert [x["score"] for x in repeated] == [x["score"] for x in alice]
        req = RecommendRequest(top_k=2, use_llm=False)
        assert (await recipe.recommend_recipes(req, db, user_id="alice"))[0].id == second.id
        assert (await recipe.recommend_recipes(req, db, user_id="bob"))[0].id == first.id

    run_in_memory(scenario)


def test_ingredients_have_restricts_candidates_and_falls_back():
    async def scenario(db):
        pork = Ingredient(name="五花肉", **complete_nutrition())
        potato = Ingredient(name="土豆", aliases='["马铃薯"]', **complete_nutrition())
        shrimp = Ingredient(name="虾仁", **complete_nutrition())

        def dish(name, ingredients, tags="[]"):
            return Recipe(
                name=name, category="家常菜", minutes=20, servings=2, tags=tags, cookware="[]",
                ingredients=[RecipeIngredient(ingredient=i, amount=100, unit="g") for i in ingredients],
            )

        db.add_all([
            dish("土豆烧肉", [pork, potato]),
            dish("酸辣土豆丝", [potato]),
            dish("白灼虾", [shrimp], tags='["清淡"]'),
        ])
        await db.flush()

        # 只推至少用到一种已有食材的菜，两种都用到的排最前
        ranked = await recipe.search_scored(db, {"ingredients_have": ["土豆", "五花肉"]}, top_k=10)
        names = [x["recipe"].name for x in ranked]
        assert names[0] == "土豆烧肉"
        assert set(names) == {"土豆烧肉", "酸辣土豆丝"}

        # 别名也算命中
        by_alias = await recipe.search_scored(db, {"ingredients_have": ["马铃薯"]}, top_k=10)
        assert {x["recipe"].name for x in by_alias} == {"土豆烧肉", "酸辣土豆丝"}

        # 一个都命中不了时退回常规推荐，不给空列表
        fallback = await recipe.search_scored(db, {"ingredients_have": ["不存在食材"]}, top_k=10)
        assert len(fallback) == 3

        # 口味条件与食材冲突时优先食材：清淡池里只有虾，但用户说了有土豆
        req = {"taste": "清淡", "ingredients_have": ["土豆", "五花肉"]}
        relaxed = await recipe.search_scored(db, req, top_k=10)
        assert {x["recipe"].name for x in relaxed} == {"土豆烧肉", "酸辣土豆丝"}
        assert "taste" not in req  # 被放宽的条件同步移除，回复摘要不再声称
        # 不带食材条件时，口味硬过滤保持原样
        strict = await recipe.search_scored(db, {"taste": "清淡"}, top_k=10)
        assert [x["recipe"].name for x in strict] == ["白灼虾"]

    run_in_memory(scenario)


def test_breakfast_recommendation_skips_lunch_dishes():
    async def scenario(db):
        egg = Ingredient(name="鸡蛋", **complete_nutrition())
        greens = Ingredient(name="空心菜", **complete_nutrition())
        rice = Ingredient(name="大米", **complete_nutrition())

        def dish(name, food, category, tags="[]"):
            return Recipe(
                name=name, category=category, minutes=10, servings=1, tags=tags, cookware="[]",
                ingredients=[RecipeIngredient(ingredient=food, amount=100, unit="g")],
            )

        db.add_all([
            dish("蒜蓉空心菜", greens, "家常菜"),
            dish("皮蛋豆腐", greens, "凉菜"),
            dish("白粥", rice, "主食"),
            dish("鸡蛋饼", egg, "家常菜", tags='["早餐"]'),
        ])
        await db.flush()

        ranked = await recipe.search_scored(db, {"meal_type": "breakfast"}, top_k=10)
        assert {x["recipe"].name for x in ranked} == {"白粥", "鸡蛋饼"}
        # 不带餐次时不受影响
        any_meal = await recipe.search_scored(db, {}, top_k=10)
        assert len(any_meal) == 4

        # 旧的「汤羹」分类与早餐互斥：优先餐次并摘掉分类条件，不回退到汤
        conflict_req = {"meal_type": "breakfast", "category": "汤羹"}
        conflict = await recipe.search_scored(db, conflict_req, top_k=10)
        assert {x["recipe"].name for x in conflict} == {"白粥", "鸡蛋饼"}
        assert "category" not in conflict_req

    run_in_memory(scenario)


def test_breakfast_falls_back_when_no_suitable_dish():
    async def scenario(db):
        greens = Ingredient(name="空心菜", **complete_nutrition())
        db.add(Recipe(
            name="蒜蓉空心菜", category="家常菜", minutes=10, servings=1, tags="[]", cookware="[]",
            ingredients=[RecipeIngredient(ingredient=greens, amount=100, unit="g")],
        ))
        await db.flush()
        ranked = await recipe.search_scored(db, {"meal_type": "breakfast"}, top_k=10)
        assert [x["recipe"].name for x in ranked] == ["蒜蓉空心菜"]

    run_in_memory(scenario)


def test_cosine_rank_orders_by_similarity():
    rows = [(1, [1.0, 0.0]), (2, json.dumps([0.0, 1.0])), (3, [0.6, 0.8])]
    assert embedding._cosine_rank([0.6, 0.8], rows) == [3, 2, 1]
    assert embedding._cosine_rank([1.0, 0.0], rows) == [1, 3, 2]


def test_zero_log_is_counted_in_daily_and_range_stats():
    async def scenario(db):
        today = date.today().isoformat()
        await diary.add_log(db, today, "lunch", nutrition=dict.fromkeys(NUTRIENT_KEYS, 0))
        summary = await diary.daily_summary(db, today)
        assert summary["totals"]["kcal"] == 0 and summary["compare"]["kcal_ratio"] == 0
        statistics = await diary.stats(db)
        assert statistics["logged_days"] == 1 and statistics["avg_kcal"] == 0

    run_in_memory(scenario)


@pytest.mark.parametrize("value", range(13))
@pytest.mark.parametrize("unit", ["g", "mg", "kcal", "%"])
def test_small_nutrient_numbers_are_not_whitelisted(value, unit):
    result = verify_numbers(f"营养数值 {value}{unit}", [100])
    assert result["pass"] is False and result["issues"] == [value]


def test_only_explicit_counts_are_ignored_and_tolerance_is_kept():
    assert verify_numbers("推荐3道菜、12种食材、20次记录、2条建议、1餐、4个", [])["pass"]
    assert verify_numbers("已经记到昨天的午餐了，共 1 项。", [])["pass"]  # 记餐成功回复不再被误拦
    assert not verify_numbers("蛋白质为2", [])["pass"]
    assert not verify_numbers("蛋白质-2g", [2])["pass"]
    assert not verify_numbers("蛋白质1.5g", [])["pass"]
    assert verify_numbers("蛋白质约10g", [10.49])["pass"]
    assert verify_numbers("约1018kcal", [1000])["pass"]
    assert verify_numbers("脂肪0g", [0])["pass"]
