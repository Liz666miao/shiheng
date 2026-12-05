"""真实图执行的回归测试，数据库和模型均与用户环境隔离。"""
import asyncio
import json
import sqlite3
from datetime import date

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents import flows, generate, orchestrator, tools
from app.db.database import Base
from app.db.models import Ingredient, MealLog, Recipe, RecipeIngredient
from app.external.llm import doubao
from app.services import config_store, embedding, safety


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    original_connect = sqlite3.connect

    def memory_only(database, *args, **kwargs):
        assert str(database) == ":memory:"
        return original_connect(database, *args, **kwargs)

    async def no_network(*args, **kwargs):
        raise AssertionError("测试不能调用外部服务")

    monkeypatch.setattr(sqlite3, "connect", memory_only)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", memory_only)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_network)
    monkeypatch.setattr(doubao, "api_key", "")
    monkeypatch.setattr(embedding, "available", lambda: False)
    monkeypatch.setattr(config_store, "_cache", {})


def run_graph(monkeypatch, scenario):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        for module in (orchestrator, flows, tools):
            monkeypatch.setattr(module, "AsyncSessionLocal", sessions)
        monkeypatch.setattr(orchestrator, "GRAPH", orchestrator.build_orchestrator())
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with sessions() as db:
                egg = Ingredient(name="鸡蛋", aliases="[]", kcal=100, protein=10, fat=5, carbs=2, fiber=0, sodium=50)
                tomato = Ingredient(name="番茄", aliases='["西红柿"]', kcal=20, protein=1, fat=0, carbs=4, fiber=1, sodium=0)
                chicken = Ingredient(name="鸡胸肉", aliases='["鸡胸"]', kcal=120, protein=24, fat=2, carbs=0, fiber=0, sodium=40)
                milk = Ingredient(name="牛奶", aliases="[]", kcal=60, protein=3, fat=3, carbs=5, fiber=0, sodium=40)
                potato = Ingredient(name="土豆", aliases='["马铃薯"]', kcal=76, protein=2, fat=0.2, carbs=16.5, fiber=0.7, sodium=2.7)
                pork = Ingredient(name="五花肉", aliases='["猪五花"]', kcal=395, protein=13.2, fat=37, carbs=2.4, fiber=0, sodium=59.4)
                oil = Ingredient(name="食用油", aliases="[]", kcal=899, protein=0, fat=99.9, carbs=0, fiber=0, sodium=0)
                salt = Ingredient(name="盐", aliases="[]", kcal=0, protein=0, fat=0, carbs=0, fiber=0, sodium=39311)
                db.add_all([egg, tomato, chicken, milk, potato, pork, oil, salt])
                db.add(Recipe(name="番茄炒蛋", minutes=15, servings=2, tags='["清淡"]', cookware="[]",
                              ingredients=[RecipeIngredient(ingredient=egg, amount=100, unit="g"),
                                           RecipeIngredient(ingredient=tomato, amount=200, unit="g")]))
                await db.commit()
            await scenario(sessions)
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_multi_turn_history_and_safety_state_reset(monkeypatch):
    async def scenario(sessions):
        first = await orchestrator.run_agent("高血压怎么治疗", "turns", [], user_id="alice")
        assert first["intent"] == "safety_stop"
        second = await orchestrator.run_agent("推荐清淡20分钟内的菜", "turns", [], user_id="alice")
        assert second["intent"] == "recommend" and second["cards"]
        assert second["llm_ready"] is False
        assert isinstance(second["latency_ms"], int) and "tokens" in second
        snapshot = await orchestrator.GRAPH.aget_state({"configurable": {"thread_id": "turns"}})
        assert len(snapshot.values["messages"]) == 4
        assert snapshot.values["messages"][-1]["role"] == "assistant"
        assert snapshot.values["ingredients"] == []
        assert second["cards"][0]["score"] > 0
    run_graph(monkeypatch, scenario)


def test_low_sodium_dish_request_routes_to_recipes(monkeypatch):
    """血压相关但只想吃菜：给低钠菜谱，不承诺疗效；要药仍拒答。"""
    async def scenario(sessions):
        result = await orchestrator.run_agent("我想吃一些降血压的菜", "low-sodium", [], user_id="alice")
        assert result["intent"] == "low_sodium"
        assert result["cards"] and result["cards"][0]["recipe_id"]
        assert result["verify"]["pass"] is True
        assert "不构成医疗建议" in result["reply"]
        assert "降血压" not in result["reply"]
        assert safety.check_banned_words(result["reply"]) == []

        blocked = await orchestrator.run_agent("我有高血压，应该吃什么药", "low-sodium-med", [], user_id="alice")
        assert blocked["intent"] == "safety_stop"
    run_graph(monkeypatch, scenario)


def test_compose_missing_recipe_from_ingredients(monkeypatch):
    """菜谱库没有、但食材库有主料时，组合成一道菜并确定性算营养。"""
    async def scenario(sessions):
        result = await orchestrator.run_agent("土豆炒五花肉", "compose", [], user_id="alice")
        assert result["intent"] == "compose"
        assert result["cards"] and result["cards"][0]["type"] == "composed"
        card = result["cards"][0]
        names = {item["name"] for item in card["ingredients"]}
        assert {"土豆", "五花肉"} <= names
        assert card["steps"] and card["nutrition"]["coverage"] == 1
        assert "土豆炒五花肉" in result["reply"]
        assert result["verify"]["pass"] is True and safety.check_banned_words(result["reply"]) == []
    run_graph(monkeypatch, scenario)


def test_emotional_recommendation_explains_reason_without_hallucination(monkeypatch):
    """失恋等偏情绪的问题：要给推荐原因和边界，不编造食物功效。"""
    async def forbidden_model(*args, **kwargs):
        raise AssertionError("情绪场景不应让模型自由生成推荐理由")

    monkeypatch.setattr(generate, "generate_reasons", forbidden_model)

    async def scenario(sessions):
        assert safety.is_emotional_distress("失恋了难受")
        assert not safety.is_emotional_distress("今天想吃辣")
        state = {
            "messages": [{"role": "user", "content": "失恋了难受"}],
            "requirement": {"taste": "清淡", "category": "汤羹"},
            "recommendations": [{
                "recipe_id": 1, "name": "番茄豆腐汤", "minutes": 20,
                "nutrition": {"kcal": 120.0, "protein": 8.0, "coverage": 1.0},
            }],
        }
        result = await flows.a1_reasons(state)
        reply = result["reply"]
        assert "胃口" in reply and "吃得下" in reply and "心理支持" in reply
        assert "番茄豆腐汤" in reply  # 仍然落在选菜上，不跑偏
        assert safety.check_banned_words(reply) == []
        for hallucination in ("改善情绪", "缓解失恋", "抗抑郁", "治愈", "疗愈", "吃了会开心"):
            assert hallucination not in reply
        card = result["cards"][0]
        assert card["reason_source"] == "template"
        assert safety.check_banned_words(card["reason"]) == []
        verified = await orchestrator.verify({**state, **result})
        assert verified["verify_result"]["pass"] is True, verified["verify_result"]
    run_graph(monkeypatch, scenario)


def test_two_meals_same_session_are_distinct_and_cancel_is_no_write(monkeypatch):
    async def scenario(sessions):
        first = await orchestrator.run_agent("帮我记一下番茄炒蛋", "meals", [], user_id="alice")
        assert first["interrupt"]["kind"] == "confirm_write"
        with pytest.raises(ValueError):
            await orchestrator.run_agent("推荐清淡菜", "meals", [], user_id="alice")
        saved = await orchestrator.resume_agent("meals", {"idem_key": "forged"}, "alice")
        assert saved["cards"][0]["type"] == "diary_saved"
        with pytest.raises(ValueError):
            await orchestrator.resume_agent("meals", {}, "alice")
        second = await orchestrator.run_agent("帮我记一下晚餐番茄炒蛋", "meals", [], user_id="alice")
        assert second["interrupt"]["idem_key"] != first["interrupt"]["idem_key"]
        assert second["interrupt"]["meal_type"] == "dinner"
        await orchestrator.resume_agent("meals", {"idem_key": "forged"}, "alice")
        third = await orchestrator.run_agent("帮我记一下番茄炒蛋", "meals", [], user_id="alice")
        assert third["interrupt"]
        cancelled = await orchestrator.resume_agent("meals", {"cancel": True}, "alice")
        assert "没有记录" in cancelled["reply"]
        async with sessions() as db:
            rows = list((await db.scalars(select(MealLog))).all())
            assert len(rows) == 2 and len({row.idem_key for row in rows}) == 2
            assert all(row.user_id == "alice" for row in rows)
            assert all(json.loads(row.nutrition_json)["kcal"] == 70 for row in rows)
    run_graph(monkeypatch, scenario)


def test_log_meal_relative_date_yesterday_and_explicit_date(monkeypatch):
    """「我昨天吃了…」必须记到昨天，而不是今天；确认卡与回复口径一致。"""
    async def scenario(sessions):
        from datetime import date, timedelta
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        result = await orchestrator.run_agent("帮我记一下，我昨天吃了番茄炒蛋", "meals", [], user_id="alice")
        payload = result["interrupt"]
        assert payload["date"] == yesterday
        assert "昨天" in payload["question"] and "今天" not in payload["question"]
        saved = await orchestrator.resume_agent("meals", {"idem_key": "forged"}, "alice")
        assert "昨天" in saved["reply"]
        async with sessions() as db:
            row = (await db.scalars(select(MealLog))).first()
            assert row.log_date == yesterday

        explicit = await orchestrator.run_agent("帮我记一下，12月5日吃了番茄炒蛋", "meals", [], user_id="alice")
        assert explicit["interrupt"]["date"] == f"{date.today().year}-12-05"
        await orchestrator.resume_agent("meals", {"cancel": True}, "alice")  # 取消待确认，避免阻塞下一轮

        # 不提日期时仍然记今天
        today = await orchestrator.run_agent("帮我记一下番茄炒蛋", "meals", [], user_id="alice")
        assert today["interrupt"]["date"] == date.today().isoformat()
        assert "今天" in today["interrupt"]["question"]
    run_graph(monkeypatch, scenario)


def test_session_owner_applies_to_start_and_resume_and_delete(monkeypatch):
    async def scenario(sessions):
        await orchestrator.run_agent("帮我记一下番茄炒蛋", "owned", [], user_id="alice")
        with pytest.raises(PermissionError):
            await orchestrator.resume_agent("owned", {}, "bob")
        with pytest.raises(PermissionError):
            await orchestrator.run_agent("你好", "owned", [], user_id="bob")
        await orchestrator.delete_user_sessions("alice")
        with pytest.raises(ValueError):
            await orchestrator.resume_agent("owned", {}, "alice")
    run_graph(monkeypatch, scenario)


def test_hc2_reresolves_names_keeps_missing_mass_and_clears_next_turn(monkeypatch):
    async def scenario(sessions):
        result = await orchestrator.run_agent("鸡蛋100克、番茄200克，算营养", "analysis", [], user_id="alice")
        assert result["interrupt"]["kind"] == "confirm_ingredients"
        result = await orchestrator.resume_agent("analysis", {"items": [
            {"name": "鸡蛋", "grams": 100},
            {"name": "西红柿", "grams": 200, "food_id": 999},
            {"name": "不认识的食材", "grams": 100},
        ], "servings": 2}, "alice")
        nutrition = result["cards"][0]["nutrition"]
        assert nutrition["kcal"] == 70 and nutrition["coverage"] == 0.75
        assert result["cards"][0]["warnings"]
        later = await orchestrator.run_agent("番茄炒蛋多少热量", "analysis", [], user_id="alice")
        assert later["interrupt"] is None and later["cards"][0]["nutrition"]["coverage"] == 1
    run_graph(monkeypatch, scenario)


def test_hc2_cancel_and_clarification_skip(monkeypatch):
    async def scenario(sessions):
        result = await orchestrator.run_agent("推荐点菜", "clarify", [], user_id="alice")
        assert result["interrupt"]["kind"] == "clarify"
        result = await orchestrator.resume_agent("clarify", {"skip": True}, "alice")
        assert result["finished"] and result["cards"]
        result = await orchestrator.run_agent("鸡蛋100克算营养", "cancel", [], user_id="alice")
        assert result["interrupt"]
        result = await orchestrator.resume_agent("cancel", {"cancel": True}, "alice")
        assert not result["cards"] and "已取消" in result["reply"]
    run_graph(monkeypatch, scenario)


def test_verifier_repair_is_executed_without_reusing_bad_reply(monkeypatch):
    async def bad_coach(state):
        return {"reply": "蛋白质只有2g，适合治疗疾病。", "cards": []}
    monkeypatch.setattr(orchestrator, "coach", bad_coach)

    async def scenario(sessions):
        result = await orchestrator.run_agent("聊聊饮食", "verify", [], user_id="alice")
        assert "2g" not in result["reply"] and "治疗疾病" not in result["reply"]
        assert result["verify"]["fallback"] and result["verify"]["corrected_issues"]
        assert result["verify"]["pass"]
    run_graph(monkeypatch, scenario)


def test_tool_dispatch_rejects_unlisted_and_write_calls(monkeypatch):
    called = []
    async def handler(args, ctx):
        called.append(args)
        return {}
    monkeypatch.setitem(tools.TOOLS, "danger", tools.ToolSpec("danger", "", {}, handler, write=True))
    async def scenario():
        assert "error" in await tools.run_tool("danger", {}, {}, allowed=[])
        assert "error" in await tools.run_tool("danger", {"confirmed": True}, {}, allowed=["danger"])
        assert "error" in await tools.run_tool("search_recipes", [], {}, allowed=["search_recipes"])
        assert not called
    asyncio.run(scenario())


@pytest.mark.parametrize("quantity", [float("nan"), float("inf"), -1, 0, True, "wrong"])
def test_confirm_write_rejects_bad_quantities(quantity):
    with pytest.raises(ValueError):
        flows._apply_write_edits([{"recipe_id": 1, "servings": 1}], "lunch",
                                 {"entries": [{"recipe_id": 1, "servings": quantity}]})


def test_confirm_write_cannot_replace_authorized_food():
    with pytest.raises(ValueError):
        flows._apply_write_edits([{"recipe_id": 1, "servings": 1}], "lunch",
                                 {"entries": [{"recipe_id": 2, "servings": 1}]})


def test_llm_requirement_invalid_shape_falls_back(monkeypatch):
    async def chat(*args, **kwargs):
        return {"tool_calls": [{"function": {"arguments": '["not an object"]'}}]}
    monkeypatch.setattr(doubao, "api_key", "test")
    monkeypatch.setattr(doubao, "chat", chat)
    result = asyncio.run(generate.parse_requirement("清淡20分钟", [], {}, {}))
    assert result["requirement"] == {"taste": "清淡", "max_minutes": 20}
    assert result["llm_failed"]


@pytest.mark.parametrize("message,meal,food,kcal", [
    ("晚上吃了 200 克鸡胸肉", "dinner", "鸡胸肉", 240),
    ("晚上吃了 200 g 鸡胸肉", "dinner", "鸡胸肉", 240),
    ("中午吃了鸡胸 200 克", "lunch", "鸡胸肉", 240),
    ("早上吃了 200 克番茄", "breakfast", "番茄", 40),
    ("早上喝了 200 g 牛奶", "breakfast", "牛奶", 120),
    ("中午喝了 200 g 牛奶", "lunch", "牛奶", 120),
    ("晚上喝了 200 g 牛奶", "dinner", "牛奶", 120),
])
def test_log_meal_spaced_amount_and_mealtime(monkeypatch, message, meal, food, kcal):
    async def scenario(sessions):
        pending = await orchestrator.run_agent(message, "spaced-meal", [], user_id="alice")
        assert pending["intent"] == "log_meal"
        payload = pending["interrupt"]
        assert payload["kind"] == "confirm_write" and payload["meal_type"] == meal
        assert payload["entries"] == [{"food_name": food, "grams": 200, "name": food}]
        assert payload["idem_key"] == f"spaced-meal:{pending['trace_id']}"
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
        saved = await orchestrator.resume_agent("spaced-meal", {}, "alice")
        assert saved["trace_id"] == pending["trace_id"]
        assert "log_meal" in saved["tool_calls"]
        async with sessions() as db:
            row = (await db.scalars(select(MealLog))).one()
            assert row.food_name == food and row.grams == 200 and row.meal_type == meal
            assert not row.recipe_id and json.loads(row.nutrition_json)["kcal"] == kcal
    run_graph(monkeypatch, scenario)


@pytest.mark.parametrize("food", ["2份番茄炒蛋", "番茄炒蛋2份", "两份番茄炒蛋", "2 份 番茄炒蛋"])
def test_log_meal_explicit_recipe_servings_override_previous_card(monkeypatch, food):
    async def scenario(sessions):
        recommended = await orchestrator.run_agent("推荐清淡20分钟内的菜", "portions", [], user_id="alice")
        recipe_id = recommended["cards"][0]["recipe_id"]
        pending = await orchestrator.run_agent(f"晚上吃了{food}", "portions", [], user_id="alice")
        assert pending["interrupt"]["entries"] == [
            {"recipe_id": recipe_id, "servings": 2, "name": "番茄炒蛋"},
        ]
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
        await orchestrator.resume_agent("portions", {}, "alice")
        async with sessions() as db:
            row = (await db.scalars(select(MealLog))).one()
            assert row.recipe_id == recipe_id and row.servings == 2 and row.meal_type == "dinner"
            assert json.loads(row.nutrition_json)["kcal"] == 70
        diary = await tools.t09_get_diary(date.today().isoformat(), date.today().isoformat(), "alice")
        assert diary["totals"]["kcal"] == 140
    run_graph(monkeypatch, scenario)


@pytest.mark.parametrize("food", ["番茄200克", "西红柿 200 克"])
def test_log_meal_exact_ingredient_beats_recipe_substring(monkeypatch, food):
    async def scenario(sessions):
        await orchestrator.run_agent("推荐清淡20分钟内的菜", "ingredient-grams", [], user_id="alice")
        pending = await orchestrator.run_agent(f"帮我记一下{food}", "ingredient-grams", [], user_id="alice")
        assert pending["interrupt"]["entries"] == [{"food_name": "番茄", "grams": 200, "name": "番茄"}]
        await orchestrator.resume_agent("ingredient-grams", {}, "alice")
        async with sessions() as db:
            row = (await db.scalars(select(MealLog))).one()
            assert row.food_name == "番茄" and not row.recipe_id and row.grams == 200
            assert json.loads(row.nutrition_json)["kcal"] == 40
    run_graph(monkeypatch, scenario)


def test_log_meal_previous_card_cannot_turn_recipe_grams_into_one_serving(monkeypatch):
    async def scenario(sessions):
        await orchestrator.run_agent("推荐清淡20分钟内的菜", "recipe-grams", [], user_id="alice")
        result = await orchestrator.run_agent("晚上吃了 200 克番茄炒蛋", "recipe-grams", [], user_id="alice")
        assert result["intent"] == "log_meal" and result["interrupt"] is None
        assert "番茄炒蛋" in result["reply"] and "不能自动按克数记录" in result["reply"]
        assert "份数" in result["reply"] and "餐盘" in result["reply"]
        assert not result["cards"] and "log_meal" not in result["tool_calls"]
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
    run_graph(monkeypatch, scenario)


def test_log_meal_unknown_items_and_estimates_are_item_specific(monkeypatch):
    async def scenario(sessions):
        pending = await orchestrator.run_agent(
            "晚上吃了鸡蛋、番茄200克、火星果50克、鸡胸肉丸100克、番茄炒蛋200克、神秘汤",
            "partial-meal", [], user_id="alice",
        )
        payload = pending["interrupt"]
        assert payload["entries"] == [
            {"food_name": "鸡蛋", "grams": 100, "name": "鸡蛋", "estimated": True},
            {"food_name": "番茄", "grams": 200, "name": "番茄"},
        ]
        assert "按常见单个重量估算" in payload["question"] and "本次未记录" in payload["question"]
        for food in ("火星果", "鸡胸肉丸", "番茄炒蛋", "神秘汤"):
            assert food in payload["question"]
        assert "不能自动按克数记录" in payload["question"]
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
        await orchestrator.resume_agent("partial-meal", {}, "alice")
        async with sessions() as db:
            rows = list((await db.scalars(select(MealLog))).all())
            assert len(rows) == 2 and all(not row.recipe_id for row in rows)
            assert {row.food_name: row.grams for row in rows} == {"鸡蛋": 100, "番茄": 200}
    run_graph(monkeypatch, scenario)


def test_log_meal_card_fallback_requires_no_explicit_food(monkeypatch):
    async def scenario(sessions):
        recommended = await orchestrator.run_agent("推荐清淡20分钟内的菜", "card-fallback", [], user_id="alice")
        unknown = await orchestrator.run_agent("帮我记一下火星果和神秘汤", "card-fallback", [], user_id="alice")
        assert unknown["interrupt"] is None and not unknown["cards"]
        assert "本次未记录" in unknown["reply"] and "火星果" in unknown["reply"] and "神秘汤" in unknown["reply"]
        pending = await orchestrator.run_agent("帮我记一下", "card-fallback", [], user_id="alice")
        assert pending["interrupt"]["entries"] == [{
            "recipe_id": recommended["cards"][0]["recipe_id"], "servings": 1, "name": "番茄炒蛋",
        }]
        await orchestrator.resume_agent("card-fallback", {"cancel": True}, "alice")
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
    run_graph(monkeypatch, scenario)


@pytest.mark.parametrize("message,expected", [
    ("中午我吃了一个苹果两根香蕉", ["一个苹果", "两根香蕉"]),
    ("我中午吃了苹果和香蕉", ["苹果", "香蕉"]),
    ("帮我记录", []),
    ("帮我记录啊，我中午吃了一个苹果两根香蕉", ["一个苹果", "两根香蕉"]),
    ("帮我记一下中午吃了一个苹果两根香蕉", ["一个苹果", "两根香蕉"]),
    ("晚上吃了 200 克鸡胸肉", ["200 克鸡胸肉"]),
    ("2份番茄炒蛋", []),
])
def test_eaten_foods_tokenization(message, expected):
    assert flows._eaten_foods(message) == expected


@pytest.mark.parametrize("text,expected", [
    ("200克鸡胸肉", ("鸡胸肉", 200.0)),
    ("200 克鸡胸肉", ("鸡胸肉", 200.0)),
    ("三两牛肉", ("牛肉", 150.0)),
    ("半斤虾", ("虾", 250.0)),
    ("2斤苹果", ("苹果", 1000.0)),
    ("苹果", ("苹果", None)),
])
def test_split_food_amount_units(text, expected):
    assert flows._split_food_amount(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("一个苹果", ("苹果", 1.0)),
    ("两根香蕉", ("香蕉", 2.0)),
    ("苹果", ("苹果", None)),
    ("2份番茄炒蛋", ("2份番茄炒蛋", None)),
])
def test_split_count_prefix_units(text, expected):
    assert flows._split_count_prefix(text) == expected


def test_log_meal_adjacent_foods_estimated_by_unit_weight(monkeypatch):
    async def scenario(sessions):
        pending = await orchestrator.run_agent(
            "我早上吃了一个鸡蛋一杯牛奶", "adjacent-foods", [], user_id="alice",
        )
        payload = pending["interrupt"]
        assert payload["kind"] == "confirm_write" and payload["meal_type"] == "breakfast"
        # 没说克数：按常见单个重量估算（鸡蛋 50g、牛奶 250g），不再是默认 100g。
        assert payload["entries"] == [
            {"food_name": "鸡蛋", "grams": 50.0, "name": "鸡蛋", "estimated": True},
            {"food_name": "牛奶", "grams": 250.0, "name": "牛奶", "estimated": True},
        ]
        assert "按常见单个重量估算" in payload["question"]
        async with sessions() as db:
            assert not list((await db.scalars(select(MealLog))).all())
        await orchestrator.resume_agent("adjacent-foods", {}, "alice")
        async with sessions() as db:
            rows = list((await db.scalars(select(MealLog))).all())
            assert len(rows) == 2 and all(not row.recipe_id for row in rows)
            assert {row.food_name: row.grams for row in rows} == {"鸡蛋": 50.0, "牛奶": 250.0}
            assert all(row.meal_type == "breakfast" for row in rows)
    run_graph(monkeypatch, scenario)


def test_diary_parse_meal_text_matches_alias_and_estimates(monkeypatch):
    """餐盘智能解析：别名命中 canonical 名、估算克数、算出热量；未匹配标 matched=False。"""
    from app.services import diary

    async def scenario(sessions):
        async with sessions() as db:
            items = await diary.parse_meal_text(db, "早上吃了一个鸡蛋、鸡胸200克和一个西红柿")
        assert [(i["food_name"], i["grams"], i["matched"]) for i in items] == [
            ("鸡蛋", 50.0, True), ("鸡胸肉", 200.0, True), ("番茄", 100.0, True),
        ]
        assert items[0]["nutrition"]["kcal"] == 50.0   # 100kcal/100g × 50g
        assert items[1]["nutrition"]["kcal"] == 240.0  # 120 × 2
        assert items[2]["nutrition"]["kcal"] == 20.0   # 西红柿 → 番茄
        async with sessions() as db:
            miss = await diary.parse_meal_text(db, "一个火星果")
        assert miss[0]["matched"] is False and miss[0]["nutrition"] is None
    run_graph(monkeypatch, scenario)


def test_diary_add_logs_batch_writes_canonical_and_nutrition(monkeypatch):
    from app.services import diary

    async def scenario(sessions):
        async with sessions() as db:
            created = await diary.add_logs_batch(
                db, log_date="2026-01-01", meal_type="lunch",
                items=[{"food_name": "鸡胸", "grams": 200}, {"food_name": "鸡蛋", "grams": 50}],
                user_id="alice",
            )
            await db.commit()
        assert [c["food_name"] for c in created] == ["鸡胸肉", "鸡蛋"]
        async with sessions() as db:
            summary = await diary.daily_summary(db, "2026-01-01", "alice")
        assert summary["totals"]["kcal"] == 290.0  # 鸡胸肉 240 + 鸡蛋 50
    run_graph(monkeypatch, scenario)


def test_recommend_exclude_ids_swaps_batch(monkeypatch):
    """「换一批」：exclude_ids 排除已展示菜谱，结果不重复。"""
    from app.schemas.recipe import RecommendRequest
    from app.services.recipe import recommend_recipes

    async def scenario(sessions):
        async with sessions() as db:
            first = await recommend_recipes(RecommendRequest(top_k=8, use_llm=False), db)
            ids = [r.id for r in first]
            assert ids, "fixture 应至少召回一道候选菜谱"
            swapped = await recommend_recipes(
                RecommendRequest(top_k=8, use_llm=False, exclude_ids=ids), db
            )
            assert all(r.id not in set(ids) for r in swapped)
    run_graph(monkeypatch, scenario)


def test_diary_add_logs_batch_shared_idem_key_keeps_all_items(monkeypatch):
    """批次共用一个 idem_key 时，第二条起不能被幂等逻辑吞掉；同批重提也不重复。"""
    from app.services import diary

    payload = {"items": [{"food_name": "鸡蛋", "grams": 50}, {"food_name": "鸡胸", "grams": 100}]}

    async def scenario(sessions):
        async with sessions() as db:
            await diary.add_logs_batch(
                db, log_date="2026-02-02", meal_type="lunch",
                items=payload["items"], user_id="alice", idem_key="batch-x",
            )
            await db.commit()
        async with sessions() as db:
            rows = list((await db.scalars(select(MealLog))).all())
        assert {r.food_name for r in rows} == {"鸡蛋", "鸡胸肉"}, {r.food_name for r in rows}
        # 同批再提交：派生键相同 → 幂等，仍是 2 条
        async with sessions() as db:
            await diary.add_logs_batch(
                db, log_date="2026-02-02", meal_type="lunch",
                items=payload["items"], user_id="alice", idem_key="batch-x",
            )
            await db.commit()
        async with sessions() as db:
            rows = list((await db.scalars(select(MealLog))).all())
        assert len(rows) == 2, len(rows)
    run_graph(monkeypatch, scenario)
