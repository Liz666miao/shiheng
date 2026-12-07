"""任务书验收用例（可独立运行，不依赖外部网络）

覆盖：
1. 能量与目标边界（U-02 / HC-4）
2. 需求解析 30 条样例（T-02 规则兜底基线）
3. 过敏原硬过滤 ≥50 条样例（U-06 / A5）
4. 排序可复现与营养贴合度（U-07）
5. 数值一致性校验（A5）
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from unittest.mock import patch

import httpx
import pytest
from pydantic_settings.sources import DotEnvSettingsSource
from sqlalchemy import URL, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

# settings 在导入时即初始化，不能等 fixture 才禁读 .env；也不创建业务日志。
with (
    patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}),
    patch.dict(os.environ, {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "DEBUG": "false", "DOUBAO_API_KEY": "", "SILICONFLOW_API_KEY": "",
    }),
    patch("loguru.logger.add"),
    patch("loguru.logger.remove"),
):
    from app.agents.generate import keyword_requirement
    from app.agents.tools import t11_verify_numbers
    from app.db.database import Base
    from app.db.models import Ingredient, Recipe, RecipeIngredient, UserProfile
    from app.external.llm import doubao
    from app.services import config_store, embedding
    from app.services.cookware import infer_cookware
    from app.services.energy import calc_bmr, calc_daily_targets
    from app.services.hard_filter import fetch_candidates, second_check
    from app.services.nutrition import calc_nutrition
    from app.services.profile import compute_targets
    from app.services.recipe import recipe_nutrition, search_scored
    from app.services.targets import nutrition_fit
    from app.services.verify import verify_numbers


# 仅由 fixture 注入，绝不保留业务数据库的连接工厂。
engine = None
AsyncSessionLocal = None


@pytest.fixture(autouse=True)
def offline_acceptance(tmp_path, monkeypatch):
    db_path = tmp_path / "acceptance.sqlite3"
    original_connect = sqlite3.connect

    def isolated_connect(database, *args, **kwargs):
        if Path(database).resolve() != db_path.resolve():
            pytest.fail("验收测试只能连接本用例的临时数据库")
        return original_connect(database, *args, **kwargs)

    def no_network(*args, **kwargs):
        pytest.fail("验收测试禁止联网")

    async def no_async_network(*args, **kwargs):
        no_network()

    async def no_semantic_rank(*args, **kwargs):
        return None

    monkeypatch.setattr(sqlite3, "connect", isolated_connect)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", isolated_connect)
    monkeypatch.setattr(DotEnvSettingsSource, "_read_env_files", lambda self: {})
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(httpx.Client, "send", no_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_async_network)
    monkeypatch.setattr(embedding, "available", lambda: False)
    monkeypatch.setattr(embedding, "rank_by_similarity", no_semantic_rank)
    monkeypatch.setattr(embedding, "_embed", no_async_network)
    monkeypatch.setattr(doubao, "api_key", "")
    monkeypatch.setattr(doubao, "chat", no_async_network)
    monkeypatch.setattr(config_store, "_cache", {})
    return db_path


@pytest.fixture
def acceptance_db(offline_acceptance, monkeypatch):
    test_engine = create_async_engine(
        URL.create("sqlite+aiosqlite", database=str(offline_acceptance))
    )
    monkeypatch.setattr(sys.modules[__name__], "engine", test_engine)
    monkeypatch.setattr(
        sys.modules[__name__], "AsyncSessionLocal",
        async_sessionmaker(test_engine, expire_on_commit=False),
    )

    async def initialize():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        data_dir = Path(__file__).resolve().parents[1] / "app" / "data"
        foods = json.loads((data_dir / "ingredients.json").read_text(encoding="utf-8"))
        recipes = json.loads((data_dir / "recipes.json").read_text(encoding="utf-8"))
        assert len(foods) >= 157 and len(recipes) >= 55
        async with AsyncSessionLocal() as db:
            ingredients = []
            for item in foods:
                values = dict(item)
                for key in ("aliases", "allergen_codes"):
                    values[key] = json.dumps(item.get(key, []), ensure_ascii=False)
                ingredients.append(Ingredient(**values))
            db.add_all(ingredients)
            await db.flush()
            # 先登记全部正式名称，避免同名别名覆盖另一条食材。
            by_name = {ingredient.name: ingredient for ingredient in ingredients}
            for ingredient in ingredients:
                for alias in json.loads(ingredient.aliases):
                    by_name.setdefault(alias, ingredient)
            for item in recipes:
                values = {key: value for key, value in item.items() if key != "ingredients"}
                for key in ("tags", "steps"):
                    values[key] = json.dumps(item.get(key, []), ensure_ascii=False)
                values["cookware"] = json.dumps(
                    infer_cookware(item["name"], item.get("category", "")),
                    ensure_ascii=False,
                )
                links = []
                for entry in item.get("ingredients", []):
                    assert entry["name"] in by_name, f"未匹配食材：{entry['name']}"
                    links.append(RecipeIngredient(
                        ingredient=by_name[entry["name"]], amount=entry["amount"],
                        unit=entry.get("unit", "g"),
                    ))
                db.add(Recipe(**values, ingredients=links))
            await db.commit()
            assert await db.scalar(select(func.count()).select_from(Ingredient)) == len(foods)
            assert await db.scalar(select(func.count()).select_from(Recipe)) == len(recipes)

    # 建表导入和每次查询都在各自 loop 关闭前 dispose，不跨 loop 保留连接。
    try:
        _run_async(initialize())
        yield
    finally:
        asyncio.run(test_engine.dispose())


def _profile(**overrides):
    values = dict(
        id=1,
        user_id="local",
        gender="female",
        age=25,
        height_cm=165,
        weight_kg=55,
        activity="light",
        goal="maintain",
        diet_type="normal",
        spice_level=1,
        max_minutes=60,
        cookware="[]",
        cuisine="",
        special_flags="[]",
        allergy_codes="[]",
        dislikes="[]",
        target_mode="auto",
        target_confirmed=False,
    )
    values.update(overrides)
    return UserProfile(**values)


# ---------------------------------------------------------------- 1. 能量边界

def test_bmr_mifflin_matches_manual():
    # 男 30 岁 175cm 70kg：10*70 + 6.25*175 - 5*30 + 5 = 1648.75
    assert abs(calc_bmr("male", 70, 175, 30) - 1648.75) < 0.01
    # 女 25 岁 165cm 55kg：550 + 1031.25 - 125 - 161 = 1295.25
    assert abs(calc_bmr("female", 55, 165, 25) - 1295.25) < 0.01


def test_under_18_no_personal_target():
    with pytest.raises(ValueError):
        calc_bmr("female", 50, 160, 17)
    targets = compute_targets(_profile(age=17))
    assert targets["restricted"] is True and targets["kcal"] is None


def test_floor_conflict_returns_two_options():
    targets = compute_targets(
        _profile(age=40, height_cm=152, weight_kg=43.5, activity="sedentary", goal="lose")
    )
    assert targets["floor_conflict"] is True
    assert targets["kcal"] == 1200 and targets["kcal_raw"] < 1200
    assert {o["key"] for o in targets["options"]} == {"adjust", "browse"}
    assert "安全下限" in targets["floor_reason"]


def test_floor_confirmed_stops_asking_and_browse_mode():
    confirmed = compute_targets(_profile(goal="lose", target_confirmed=True,
                                        age=40, height_cm=152, weight_kg=43.5,
                                        activity="sedentary"))
    assert confirmed["options"] == [] and confirmed["kcal"] == 1200

    browse = compute_targets(_profile(goal="lose", target_mode="browse"))
    assert browse["browse_only"] is True and browse["kcal"] is None


def test_goal_deficit_capped_at_20_percent():
    targets = calc_daily_targets("male", 80, 180, 30, "moderate", "lose")
    assert targets["kcal_raw"] <= int(targets["tdee"] * 0.8)


# ---------------------------------------------------------------- 2. 需求解析 30 条

PARSE_CASES = [
    ("想吃清淡点的", {"taste": "清淡"}),
    ("少油少盐的家常菜", {"taste": "清淡"}),
    ("不辣的就行", {"taste": "清淡"}),
    ("养胃一点的", {"taste": "清淡"}),
    ("来点辣的开胃", {"taste": "辣"}),
    ("今天想吃辣的", {"taste": "辣"}),
    ("想吃酸甜口", {"taste": "酸甜"}),
    ("来点甜口的", {"taste": "酸甜"}),
    ("20 分钟内能做好", {"max_minutes": 20}),
    ("30分钟搞定的菜", {"max_minutes": 30}),
    ("15 分钟的快手菜", {"max_minutes": 15}),
    ("简单点，要快", {"max_minutes": 20}),
    ("做个汤", {"category": "汤羹"}),
    ("想喝汤", {"category": "汤羹"}),
    ("来个凉菜", {"category": "凉菜"}),
    ("凉拌黄瓜", {"category": "凉菜"}),
    ("想吃主食", {"category": "主食"}),
    ("蛋炒饭", {"category": "主食"}),
    ("来碗面", {"category": "主食"}),
    ("川菜有什么", {"cuisine": "川菜"}),
    ("粤菜清淡", {"cuisine": "粤菜"}),
    ("江浙口味", {"cuisine": "江浙"}),
    ("家常菜推荐", {"cuisine": "家常"}),
    ("早餐吃什么", {"meal_type": "breakfast"}),
    ("中午吃什么", {"meal_type": "lunch"}),
    ("晚饭推荐", {"meal_type": "dinner"}),
    ("清淡的汤", {"taste": "清淡", "category": "汤羹"}),
    ("20分钟来个辣菜", {"taste": "辣", "max_minutes": 20}),
    ("早餐想吃清淡的", {"meal_type": "breakfast", "taste": "清淡"}),
    ("晚饭来个汤", {"meal_type": "dinner", "category": "汤羹"}),
]


@pytest.mark.parametrize("message,expected", PARSE_CASES)
def test_keyword_requirement_30_samples(message, expected):
    parsed = keyword_requirement(message)
    for key, value in expected.items():
        assert parsed.get(key) == value, f"{message} -> {parsed}"


# ---------------------------------------------------------------- 3. 过敏原 50+ 样例

def _run_async(coro):
    """每次测试独立事件循环，结束时释放连接池，避免跨 loop 复用"""
    async def _wrapped():
        try:
            return await coro
        finally:
            await engine.dispose()

    return asyncio.run(_wrapped())


def _load_recipes():
    async def _run():
        async with AsyncSessionLocal() as db:
            stmt = select(Recipe).options(
                selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient)
            )
            return list((await db.execute(stmt)).scalars().all())

    return _run_async(_run())


def test_allergen_hard_filter_50_cases(acceptance_db):
    """对每个含过敏原的菜谱×过敏原组合，硬过滤后不得再出现，A5 复核也能拦住"""
    recipes = _load_recipes()
    assert len(recipes) >= 50

    async def _run():
        cases = 0
        violations = []
        async with AsyncSessionLocal() as db:
            for recipe in recipes:
                codes = set()
                for ri in recipe.ingredients:
                    codes |= set(json.loads(ri.ingredient.allergen_codes or "[]"))
                for code in codes:
                    cases += 1
                    survivors = await fetch_candidates(db, allergen_codes=[code])
                    if any(r.id == recipe.id for r in survivors):
                        violations.append((recipe.name, code))
                    assert second_check(recipe, {"allergen_codes": [code]})
        return cases, violations

    cases, violations = _run_async(_run())
    assert cases >= 50, f"过敏原样例只有 {cases} 条"
    assert violations == [], f"硬过滤漏网：{violations[:5]}"


# ---------------------------------------------------------------- 4. 排序可复现

def test_ranking_reproducible(acceptance_db):
    requirement = {"taste": "清淡", "max_minutes": 30}

    async def _run():
        async with AsyncSessionLocal() as db:
            first = await search_scored(db, dict(requirement), {"cookware": []}, top_k=10)
            second = await search_scored(db, dict(requirement), {"cookware": []}, top_k=10)
            return first, second

    first, second = _run_async(_run())
    assert first and second, "排序验收必须有实际候选，不能以空结果通过"
    assert all(not item["route_hits"]["semantic"] for item in first + second)
    assert [x["recipe"].id for x in first] == [x["recipe"].id for x in second]
    assert [round(x["score"], 4) for x in first] == [round(x["score"], 4) for x in second]


def test_micronutrient_condition_filters(acceptance_db):
    """维生素/矿物质条件必须由程序按克数算完再硬过滤，不能只靠模型表达。"""

    async def _run():
        async with AsyncSessionLocal() as db:
            items = await search_scored(db, {"vitamin_c_min": 30}, {"cookware": []}, top_k=20)
            return [(item["recipe"].name, recipe_nutrition(item["recipe"]).get("vitamin_c"))
                    for item in items]

    rows = _run_async(_run())
    assert rows, "维C条件不应筛空"
    assert all(value is not None and value >= 30 for _, value in rows)


def test_nutrition_fit_participates(acceptance_db):
    recipes = _load_recipes()
    targets = compute_targets(_profile())
    assert targets["restricted"] is False
    fits = [nutrition_fit(recipe_nutrition(r), targets) for r in recipes[:10]]
    assert any(f is not None and f > 0 for f in fits)


def test_cookware_filter_only_keeps_available(acceptance_db):
    async def _run():
        async with AsyncSessionLocal() as db:
            return await fetch_candidates(db, cookware=["蒸锅"])

    recipes = _run_async(_run())
    assert recipes, "蒸锅应至少能过滤出蒸菜"
    for recipe in recipes:
        assert set(json.loads(recipe.cookware or "[]")) <= {"蒸锅"}
        assert second_check(recipe, {"cookware": ["蒸锅"]}) == []


# ---------------------------------------------------------------- 5. 数值一致性

def test_verify_numbers_blocks_invented_value():
    nutrition = calc_nutrition(
        [{"name": "鸡胸肉", "amount": 200, "unit": "g"}],
        1,
        {"鸡胸肉": {"kcal": 133, "protein": 24.6, "fat": 5, "carbs": 2.5,
                    "fiber": 0, "sodium": 45, "edible_rate": 1}},
    )
    allowed = [
        nutrition["kcal"], nutrition["protein"], nutrition["fat"],
        nutrition["carbs"], nutrition["sodium"], nutrition["coverage"] * 100,
    ]
    good = f"每份约 {int(nutrition['kcal'])} kcal，蛋白质 {nutrition['protein']} g"
    assert t11_verify_numbers(good, allowed)["pass"] is True
    assert verify_numbers(good, allowed)["pass"] is True
    bad = "每份约 8888 kcal"
    assert t11_verify_numbers(bad, allowed)["pass"] is False
