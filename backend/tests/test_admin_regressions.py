"""后台回归：独立 ASGI 应用 + 每例内存 SQLite，不启动真实应用或访问业务数据库。"""
import asyncio
import json
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import admin
from app.core.config import settings
from app.db.database import Base, get_db
from app.db.models import AuditLog, Ingredient, Recipe, RecipeIngredient, ReviewItem
from app.schemas.admin import IngredientUpsert


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    """ASGITransport 不走 HTTPTransport；若意外调用外部服务，立即失败。"""
    def denied(*args, **kwargs):
        raise AssertionError("后台回归禁止外部网络请求")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", denied)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", denied)


@asynccontextmanager
async def sandbox():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def isolated_db():
        async with sessions() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    app = FastAPI()  # 不导入 main，不触发 init_db / seed / lifespan。
    app.include_router(admin.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = isolated_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://isolated.test",
            headers={"X-Admin-Token": settings.admin_token},
        ) as client:
            yield client, sessions
    finally:
        await engine.dispose()


ROOT = "/api/v1/admin"


def ingredient_payload(**overrides):
    data = dict(name="鸡蛋", kcal=100, protein=10, carbs=15, fat=0, fiber=0,
                sodium=5, edible_rate=1, source="隔离测试来源", aliases=["鸡子"], allergen_codes=["egg"])
    return data | overrides


def recipe_payload(**overrides):
    data = dict(name="蒸蛋", category="家常菜", cuisine="家常", tags=["清淡", "早餐"],
                steps=["打散鸡蛋", "蒸十分钟"], minutes=15, difficulty="简单", servings=2,
                cookware=["蒸锅"], image_url="/images/egg.jpg", description="保留原有简介与图片。",
                ingredients=[{"name": "鸡蛋", "amount": 120, "unit": "g"}])
    return data | overrides


async def seed_food(sessions, **overrides):
    data = ingredient_payload(**overrides)
    for key in ("aliases", "allergen_codes"):
        data[key] = json.dumps(data[key], ensure_ascii=False)
    async with sessions() as db:
        food = Ingredient(**data)
        db.add(food)
        await db.commit()
        return food.id


async def seed_recipe(sessions, **overrides):
    food_id = await seed_food(sessions)
    data = recipe_payload(**overrides)
    references = data.pop("ingredients")
    for key in ("tags", "steps", "cookware"):
        data[key] = json.dumps(data[key], ensure_ascii=False)
    async with sessions() as db:
        recipe = Recipe(**data, ingredients=[
            RecipeIngredient(ingredient_id=food_id, amount=i["amount"], unit=i["unit"])
            for i in references
        ])
        db.add(recipe)
        await db.commit()
        return recipe.id


async def approve(client, review_id, **extra):
    return await client.post(f"{ROOT}/review/{review_id}/decide", json={"status": "approved", **extra})


async def count_rows(sessions, model):
    async with sessions() as db:
        return await db.scalar(select(func.count()).select_from(model))


def test_recipe_list_edit_roundtrip_keeps_all_fields_and_replaces_relations():
    async def run():
        async with sandbox() as (client, sessions):
            recipe_id = await seed_recipe(sessions)
            original = (await client.get(f"{ROOT}/recipes")).json()[0]
            for field, value in recipe_payload().items():
                if field != "ingredients":
                    assert original[field] == value
            edited = {**original, "minutes": 20}
            edited["ingredients"] = [{"name": "鸡蛋", "amount": 150, "unit": "g"}]
            response = await client.put(f"{ROOT}/recipes/{recipe_id}", json=edited)
            assert response.status_code == 200, response.text
            pending = (await client.get(f"{ROOT}/review")).json()[0]
            assert pending["current"]["minutes"] == 15
            assert pending["payload"]["minutes"] == 20
            assert pending["blocking"] == [] and not pending["target_missing"]
            result = await approve(client, response.json()["review_id"])
            assert result.status_code == 200, result.text  # 覆盖 MissingGreenlet 回归。
            saved = (await client.get(f"{ROOT}/recipes")).json()[0]
            for field in ("steps", "description", "image_url", "cookware", "tags", "cuisine", "category", "servings"):
                assert saved[field] == original[field]
            assert saved["minutes"] == 20 and saved["ingredients"][0]["amount"] == 150
            assert await count_rows(sessions, RecipeIngredient) == 1
    asyncio.run(run())


def test_partial_recipe_update_preserves_omitted_content_and_cookware():
    async def run():
        async with sandbox() as (client, sessions):
            recipe_id = await seed_recipe(sessions, cookware=["电饭煲"])
            response = await client.put(f"{ROOT}/recipes/{recipe_id}", json={"name": "新版蒸蛋"})
            assert response.status_code == 200
            result = await approve(client, response.json()["review_id"])
            assert result.status_code == 200, result.text
            saved = (await client.get(f"{ROOT}/recipes")).json()[0]
            assert saved["name"] == "新版蒸蛋"
            assert saved["steps"] == recipe_payload()["steps"]
            assert saved["description"] == recipe_payload()["description"]
            assert saved["image_url"] == recipe_payload()["image_url"]
            assert saved["cookware"] == ["电饭煲"]
            assert saved["ingredients"][0]["amount"] == 120
    asyncio.run(run())


def test_explicit_empty_content_clears_and_empty_cookware_is_inferred():
    async def run():
        async with sandbox() as (client, sessions):
            recipe_id = await seed_recipe(sessions)
            response = await client.put(f"{ROOT}/recipes/{recipe_id}", json={
                "name": "烤蛋", "steps": [], "description": "", "image_url": "", "cookware": [],
            })
            result = await approve(client, response.json()["review_id"])
            assert result.status_code == 200, result.text
            saved = (await client.get(f"{ROOT}/recipes")).json()[0]
            assert saved["steps"] == [] and saved["description"] == "" and saved["image_url"] == ""
            assert saved["cookware"] == ["烤箱"]
    asyncio.run(run())


def test_create_recipe_initializes_relationship_and_infers_cookware():
    async def run():
        async with sandbox() as (client, sessions):
            await seed_food(sessions)
            response = await client.post(f"{ROOT}/recipes", json=recipe_payload(cookware=[]))
            result = await approve(client, response.json()["review_id"])
            assert result.status_code == 200, result.text
            saved = (await client.get(f"{ROOT}/recipes")).json()[0]
            assert saved["cookware"] == ["蒸锅"]
            assert saved["ingredients"][0]["name"] == "鸡蛋"
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["recipe", "ingredient"])
def test_deleted_update_target_returns_409_without_recreation(kind):
    async def run():
        async with sandbox() as (client, sessions):
            if kind == "recipe":
                target_id = await seed_recipe(sessions)
                response = await client.put(f"{ROOT}/recipes/{target_id}", json=recipe_payload())
                model = Recipe
            else:
                target_id = await seed_food(sessions)
                response = await client.post(f"{ROOT}/ingredients", json=ingredient_payload())
                model = Ingredient
            assert response.status_code == 200
            review_id = response.json()["review_id"]
            # 仅删除此测试内存库的模拟目标，绝不操作真实数据库。
            async with sessions() as db:
                await db.delete(await db.get(model, target_id))
                await db.commit()
            pending = (await client.get(f"{ROOT}/review")).json()[0]
            assert pending["target_missing"] and pending["current"] is None
            result = await approve(client, review_id, ack_warnings=True)
            assert result.status_code == 409, result.text
            assert await count_rows(sessions, model) == 0
            async with sessions() as db:
                assert (await db.get(ReviewItem, review_id)).status == "pending"
    asyncio.run(run())


def test_approval_rechecks_ingredient_removed_after_submission():
    async def run():
        async with sandbox() as (client, sessions):
            food_id = await seed_food(sessions)
            response = await client.post(f"{ROOT}/recipes", json=recipe_payload())
            assert response.json()["warnings"] == []
            review_id = response.json()["review_id"]
            async with sessions() as db:
                await db.delete(await db.get(Ingredient, food_id))
                await db.commit()
            result = await approve(client, review_id, ack_warnings=True)
            assert result.status_code == 422 and "不在食材库" in result.text
            pending = (await client.get(f"{ROOT}/review")).json()[0]
            assert any("不在食材库" in text for text in pending["blocking"])
            assert await count_rows(sessions, Recipe) == 0
            assert await count_rows(sessions, RecipeIngredient) == 0
            async with sessions() as db:
                assert (await db.get(ReviewItem, review_id)).status == "pending"
                assert not await db.scalar(select(AuditLog).where(AuditLog.action == "review.approved"))
    asyncio.run(run())


def test_current_reference_validation_replaces_stale_submission_warnings():
    async def run():
        async with sandbox() as (client, sessions):
            response = await client.post(f"{ROOT}/recipes", json=recipe_payload())
            review_id = response.json()["review_id"]
            assert any("不在食材库" in w for w in response.json()["warnings"])
            blocked = await approve(client, review_id, ack_warnings=True)
            assert blocked.status_code == 422
            await seed_food(sessions)
            pending = (await client.get(f"{ROOT}/review")).json()[0]
            assert pending["warnings"] == []
            result = await approve(client, review_id)
            assert result.status_code == 200, result.text
    asyncio.run(run())


def test_apply_does_not_silently_skip_missing_references():
    async def run():
        async with sandbox() as (_, sessions):
            await seed_food(sessions)
            data = recipe_payload(ingredients=[{"name": "鸡蛋", "amount": 20}, {"name": "缺失食材", "amount": 10}])
            async with sessions() as db:
                item = ReviewItem(kind="recipe", action="create", payload=json.dumps(data))
                with pytest.raises(HTTPException) as error:
                    await admin._apply(db, item)
                assert error.value.status_code == 422
                assert not db.new
            assert await count_rows(sessions, Recipe) == 0
    asyncio.run(run())


@pytest.mark.parametrize("kcal,expected", [(85, False), (115, False), (84.99, True), (115.01, True), (100, False)])
def test_energy_warning_uses_strict_fifteen_percent_boundary(kcal, expected):
    payload = IngredientUpsert(**ingredient_payload(kcal=kcal))
    warnings = admin._validate_ingredient(payload)
    assert any("4P+4C+9F" in w for w in warnings) is expected


@pytest.mark.parametrize("kcal,expected", [(0, False), (1, True)])
def test_energy_warning_handles_zero_estimate(kcal, expected):
    warnings = admin._validate_ingredient(IngredientUpsert(**ingredient_payload(kcal=kcal, protein=0, carbs=0, fat=0)))
    assert any("4P+4C+9F" in w for w in warnings) is expected


def test_missing_macros_do_not_get_imputed_for_energy_check():
    warnings = admin._validate_ingredient(IngredientUpsert(**ingredient_payload(protein=None, source="  ")))
    assert not any("4P+4C+9F" in w for w in warnings)
    assert any("来源为空" in w for w in warnings)
    assert any("null" in w for w in warnings)
    assert admin._blocking_warnings(warnings) == []


def test_warnings_require_explicit_acknowledgement_and_audit_it():
    async def run():
        async with sandbox() as (client, sessions):
            response = await client.post(f"{ROOT}/ingredients", json=ingredient_payload(kcal=200, source=""))
            review_id = response.json()["review_id"]
            assert any("4P+4C+9F" in w for w in response.json()["warnings"])
            assert any("来源为空" in w for w in response.json()["warnings"])
            for extra in ({}, {"ack_warnings": False}, {"ack_warnings": "true"}):
                result = await approve(client, review_id, **extra)
                assert result.status_code == 422
                assert await count_rows(sessions, Ingredient) == 0
            result = await approve(client, review_id, ack_warnings=True, note="已核实差异")
            assert result.status_code == 200, result.text
            async with sessions() as db:
                log = await db.scalar(select(AuditLog).where(AuditLog.action == "review.approved"))
                detail = json.loads(log.detail)
                assert detail["ack_warnings"] is True and detail["note"] == "已核实差异"
                assert len(detail["warnings"]) == 2
            assert (await approve(client, review_id, ack_warnings=True)).status_code == 409
    asyncio.run(run())


def test_missing_nutrients_remain_null_after_approved_warning():
    async def run():
        async with sandbox() as (client, sessions):
            response = await client.post(f"{ROOT}/ingredients", json={"name": "未知食材", "source": "自测未完成"})
            review_id = response.json()["review_id"]
            assert (await approve(client, review_id)).status_code == 422
            result = await approve(client, review_id, ack_warnings=True)
            assert result.status_code == 200, result.text
            saved = (await client.get(f"{ROOT}/ingredients")).json()[0]
            for field in ("kcal", "protein", "fat", "carbs", "fiber", "sodium"):
                assert saved[field] is None
            async with sessions() as db:
                row = await db.scalar(select(Ingredient))
                assert row.kcal is None and row.sodium is None
    asyncio.run(run())


def test_clean_ingredient_approval_does_not_require_ack():
    async def run():
        async with sandbox() as (client, _):
            response = await client.post(f"{ROOT}/ingredients", json=ingredient_payload())
            assert response.json()["warnings"] == []
            assert (await approve(client, response.json()["review_id"])).status_code == 200
    asyncio.run(run())


def test_rejecting_blocked_draft_needs_no_ack_and_does_not_write_recipe():
    async def run():
        async with sandbox() as (client, sessions):
            response = await client.post(f"{ROOT}/recipes", json=recipe_payload())
            result = await client.post(f"{ROOT}/review/{response.json()['review_id']}/decide", json={"status": "rejected"})
            assert result.status_code == 200 and result.json()["status"] == "rejected"
            assert await count_rows(sessions, Recipe) == 0
    asyncio.run(run())


def test_duplicate_created_after_submission_is_not_silently_overwritten():
    async def run():
        async with sandbox() as (client, sessions):
            response = await client.post(f"{ROOT}/ingredients", json=ingredient_payload(kcal=110))
            await seed_food(sessions, kcal=100)
            result = await approve(client, response.json()["review_id"], ack_warnings=True)
            assert result.status_code == 409
            saved = (await client.get(f"{ROOT}/ingredients")).json()[0]
            assert saved["kcal"] == 100
    asyncio.run(run())


def test_legacy_draft_is_revalidated_instead_of_trusting_empty_warning_snapshot():
    async def run():
        async with sandbox() as (client, sessions):
            async with sessions() as db:
                item = ReviewItem(kind="ingredient", action="create", payload=json.dumps(ingredient_payload(source="")), warnings="[]")
                db.add(item)
                await db.commit()
                review_id = item.id
            result = await approve(client, review_id)
            assert result.status_code == 422 and "ack_warnings" in result.text
            assert (await approve(client, review_id, ack_warnings=True)).status_code == 200
    asyncio.run(run())


def test_invalid_amount_is_reported_as_blocking_not_server_error():
    async def run():
        async with sandbox() as (client, sessions):
            await seed_food(sessions)
            response = await client.post(f"{ROOT}/recipes", json=recipe_payload(ingredients=[{"name": "鸡蛋", "amount": "无法解析"}]))
            assert response.status_code == 200
            assert (await approve(client, response.json()["review_id"], ack_warnings=True)).status_code == 422
    asyncio.run(run())


def test_admin_form_and_warning_ack_ui_contract_without_browser_or_network():
    """用已有 Node 执行页面函数，DOM/API 均为内存桩；不新增前端依赖。"""
    node = shutil.which("node")
    if not node:
        pytest.skip("可选的 UI 契约检查需要 Node.js")
    html = Path(__file__).resolve().parents[2] / "admin" / "index.html"
    script = r'''
const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const source = fs.readFileSync(process.argv[1], 'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
new vm.Script(source); // 包括启动代码的全量语法检查。
const elements = {'#ingAdd': {}};
const context = vm.createContext({
  localStorage: {getItem: () => ''},
  document: {querySelector: key => elements[key]},
  setTimeout, clearTimeout,
  fetch: () => {throw new Error('禁止真实网络请求');}
});
vm.runInContext(source.split('/* ---------------- 启动 ---------------- */')[0], context);
let modal, requests = [], pageHtml = '';
context.showModal = (title, body, confirm) => { modal = {title, body, confirm}; };
context.toast = () => {};
context.renderRecipes = async () => {};
context.renderIngredients = async () => {};
context.api = async (path, options) => {
  requests.push({path, payload: JSON.parse(options.body)});
  return {review_id: 1, warnings: []};
};
const recipe = {
  id: 1, name: '蒸蛋', category: '家常菜', cuisine: '家常', minutes: 15, difficulty: '简单', servings: 2,
  tags: ['清淡'], steps: ['打散鸡蛋', '蒸十分钟'], description: '保留简介', image_url: '/images/a.jpg?x=1&y=2',
  cookware: ['电饭煲'], ingredients: [{name: '鸡蛋', amount: 120, unit: 'g'}]
};
for (const [key, value] of Object.entries({name: recipe.name, category: recipe.category, cuisine: recipe.cuisine,
    minutes: '25', difficulty: recipe.difficulty, servings: '2', tags: '清淡', steps: recipe.steps.join('\n'),
    description: recipe.description, image: recipe.image_url, cookware: '电饭煲'})) {
  elements['#f-' + key] = {value};
}
elements['#ing-list'] = {querySelectorAll: () => [{querySelector: key => ({
  '.ing-name': {value: '鸡蛋'}, '.ing-amount': {value: '120'}, '.ing-unit': {value: 'g'}
})[key]}]};
(async () => {
  context.openRecipeForm(recipe);
  assert.ok(modal.body.includes('/images/a.jpg?x=1&amp;y=2'));
  assert.ok(modal.body.includes('打散鸡蛋\n蒸十分钟'));
  assert.ok(modal.body.includes('电饭煲'));
  assert.equal(await modal.confirm(), true);
  const saved = requests.pop();
  assert.equal(saved.path, '/api/v1/admin/recipes/1');
  for (const field of ['steps', 'description', 'image_url', 'cookware', 'ingredients']) {
    assert.deepEqual(saved.payload[field], recipe[field]);
  }
  assert.equal(saved.payload.minutes, 25);

  for (const [key, value] of Object.entries({name: '鸡蛋', aliases: '', kcal: '', protein: '', fat: '',
      carbs: '', fiber: '', sodium: '', edible: '1', allergens: '', source: ''})) {
    elements['#i-' + key] = {value};
  }
  context.openIngredientForm(null);
  assert.equal(await modal.confirm(), true);
  const ingredient = requests.pop().payload;
  for (const field of ['kcal', 'protein', 'fat', 'carbs', 'fiber', 'sodium']) assert.equal(ingredient[field], null);

  const ack = {checked: false, disabled: false, dataset: {ack: '7'}};
  const note = {value: '人工确认', disabled: false};
  const ok = {dataset: {ok: '7'}, disabled: true};
  const no = {dataset: {no: '7'}, disabled: false};
  const card = {
    querySelector: selector => selector === '[data-ack]' ? ack : note,
    querySelectorAll: () => [ok, no, ack, note]
  };
  ok.closest = no.closest = () => card;
  elements['#view'] = {
    querySelector: () => ok,
    querySelectorAll: selector => selector === '[data-ack]' ? [ack] : [ok, no]
  };
  elements['#reviewRefresh'] = {};
  context.page = (title, sub, body) => {pageHtml = body;};
  context.api = async (path, options) => {
    if (options) {requests.push(JSON.parse(options.body)); return {ok: true};}
    return [{id: 7, kind: 'ingredient', action: 'update', created_at: '', warnings: ['来源为空 <test>'],
      blocking: [], target_missing: false, current: {name: '鸡蛋', source: '旧来源'}, payload: {name: '鸡蛋', source: ''}}];
  };
  await context.renderReview();
  assert.ok(pageHtml.includes('type="checkbox"'));
  assert.ok(!pageHtml.includes(' checked'));
  assert.ok(pageHtml.includes('data-ok="7" disabled'));
  assert.ok(pageHtml.includes('当前正式数据') && pageHtml.includes('待生效草稿'));
  assert.ok(pageHtml.includes('&lt;test&gt;') && !pageHtml.includes('<test>'));
  ack.checked = true;
  ack.onchange();
  assert.equal(ok.disabled, false);
  await ok.onclick();
  assert.deepEqual(requests.pop(), {status: 'approved', note: '人工确认', ack_warnings: true});
  // 现有正式记录的删除仍保留原确认，不在测试中执行删除请求。
  assert.ok(source.includes("if (!confirm('确定删除菜谱"));
  assert.ok(source.includes("if (!confirm('确定删除食材"));
  console.log('UI form preservation / null / warning acknowledgement: OK');
})().catch(error => {console.error(error); process.exitCode = 1;});
'''
    result = subprocess.run([node, "-e", script, str(html)], text=True, encoding="utf-8", capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
