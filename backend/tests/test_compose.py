"""组合菜规则与确定性营养测试"""
import asyncio
import json
import re

from app.agents import generate
from app.db.models import Ingredient
from app.external.llm import doubao
from app.services import compose


def food(name, aliases="[]", kcal=100, protein=5, fat=2, carbs=10, fiber=1, sodium=10, allergen="[]"):
    return Ingredient(
        name=name, aliases=aliases, kcal=kcal, protein=protein, fat=fat,
        carbs=carbs, fiber=fiber, sodium=sodium, edible_rate=1.0, allergen_codes=allergen,
    )


def make_index():
    foods = [
        food("土豆", '["马铃薯","洋芋"]', kcal=76, protein=2, fat=0.2, carbs=16.5, fiber=0.7, sodium=2.7),
        food("五花肉", '["猪五花"]', kcal=395, protein=13.2, fat=37, carbs=2.4, fiber=0, sodium=59.4),
        food("青椒", kcal=22, protein=1, fat=0.2, carbs=5, fiber=1.4, sodium=3),
        food("番茄", kcal=20, protein=1, fat=0.2, carbs=4, fiber=1, sodium=5),
        food("鸡蛋", kcal=144, protein=13.3, fat=8.8, carbs=2.8, fiber=0, sodium=131.5),
        food("豆腐", kcal=82, protein=8.1, fat=3.7, carbs=4.2, fiber=0.4, sodium=7.2, allergen='["soy"]'),
        food("食用油", kcal=899, protein=0, fat=99.9, carbs=0, fiber=0, sodium=0),
        food("盐", kcal=0, protein=0, fat=0, carbs=0, fiber=0, sodium=39311),
    ]
    index = {}
    for item in foods:
        index[item.name] = item
        for alias in json.loads(item.aliases or "[]"):
            index[alias] = item
    return index


def test_extract_dish_name():
    assert compose.extract_dish_name("我想吃土豆炒五花肉") == "土豆炒五花肉"
    assert compose.extract_dish_name("红烧肉怎么做") == "红烧肉"
    assert compose.extract_dish_name("番茄炒蛋的做法") == "番茄炒蛋"
    assert compose.extract_dish_name("帮我记一下我吃了土豆炒五花肉") is None
    assert compose.extract_dish_name("推荐几道菜") is None
    assert compose.extract_dish_name("土豆") is None


def test_split_components_and_shape_suffix():
    index = make_index()
    assert compose.split_components("土豆炒五花肉", index) == ["土豆", "五花肉"]
    assert compose.split_components("青椒土豆丝", index) == ["青椒", "土豆"]
    assert compose.split_components("番茄炒蛋", index) == ["番茄", "鸡蛋"]
    assert compose.split_components("红烧肉", index) == ["五花肉"]


def test_rule_spec_grams_and_seasonings():
    index = make_index()
    spec = compose.rule_spec("土豆炒五花肉", index)
    grams = {item["name"]: item["grams"] for item in spec["ingredients"]}
    assert grams == {"土豆": 200, "五花肉": 150}

    built = compose.build_dish(spec, index, {}, servings=1)
    assert built is not None
    card = built["card"]
    assert card["type"] == "composed" and card["ai_generated"] is True
    assert "recipe_id" not in card
    assert {"食用油", "盐"} <= {item["name"] for item in card["ingredients"]}
    assert card["steps"]
    assert not re.search(r"\d", card["reason"])
    assert card["nutrition"]["coverage"] == 1


def test_nutrition_is_deterministic():
    index = make_index()
    spec = compose.rule_spec("土豆炒五花肉", index)
    first = compose.build_dish(spec, index, {}, servings=1)
    second = compose.build_dish(spec, index, {}, servings=1)
    assert first["nutrition"] == second["nutrition"]
    assert first["card"]["ingredients"] == second["card"]["ingredients"]


def test_allergen_and_dislike_filter_can_block_dish():
    index = make_index()
    spec = compose.rule_spec("青椒炒豆腐", index)
    assert compose.build_dish(spec, index, {"allergen_codes": ["soy"]}) is None
    assert compose.build_dish(
        compose.rule_spec("土豆炒五花肉", index), index, {"dislikes": ["五花肉"]}
    ) is None
    assert compose.build_dish(
        compose.rule_spec("土豆炒五花肉", index), index, {"diet_type": "vegetarian"}
    ) is None


def test_single_name_dish_alias_allowed():
    index = make_index()
    spec = compose.rule_spec("红烧肉", index)
    built = compose.build_dish(spec, index, {}, min_mains=spec["_min_mains"])
    assert built is not None
    assert "五花肉" in {item["name"] for item in built["card"]["ingredients"]}


def test_llm_compose_requires_known_and_must_use(monkeypatch):
    async def fake_chat(*args, **kwargs):
        return {
            "content": json.dumps({
                "name": "土豆炒五花肉", "method": "炒", "servings": 1, "minutes": 15,
                "ingredients": [{"name": "土豆", "grams": 200}, {"name": "火星菜", "grams": 100}],
                "steps": ["炒熟"], "description": "家常做法",
            }, ensure_ascii=False)
        }

    monkeypatch.setattr(doubao, "api_key", "test")
    monkeypatch.setattr(doubao, "chat", fake_chat)
    result = asyncio.run(generate.compose_dish(
        "土豆炒五花肉", "土豆炒五花肉", ["土豆", "五花肉"], ["土豆", "五花肉"]
    ))
    assert result is None  # 缺 must_use 且含未知食材

    async def good_chat(*args, **kwargs):
        return {
            "content": json.dumps({
                "name": "土豆炒五花肉", "method": "炒", "servings": 1, "minutes": 15,
                "ingredients": [{"name": "土豆", "grams": 200}, {"name": "五花肉", "grams": 150}],
                "steps": ["炒熟"], "description": "家常做法",
            }, ensure_ascii=False)
        }

    monkeypatch.setattr(doubao, "chat", good_chat)
    result = asyncio.run(generate.compose_dish(
        "土豆炒五花肉", "土豆炒五花肉", ["土豆", "五花肉"], ["土豆", "五花肉"]
    ))
    assert result and {item["name"] for item in result["ingredients"]} == {"土豆", "五花肉"}
