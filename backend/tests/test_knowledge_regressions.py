"""离线知识库回归：SQLite JSON 仅验证持久化契约，不代表真实 pgvector 验收。"""
import asyncio
import json
import math
from contextlib import asynccontextmanager
from functools import wraps
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest
from pydantic_settings import DotEnvSettingsSource, EnvSettingsSource


def denied(*args, **kwargs):
    raise AssertionError("知识库离线测试禁止外部 HTTP、真实模型或意外写入")


# 必须早于任何 app / 既有测试 helper 导入：不读取 .env，不构建业务库引擎，
# 不让 logger.add 创建日志文件。配置值仅存在于测试进程，不修改任何配置文件。
with (
    patch.object(DotEnvSettingsSource, "__call__", return_value={}),
    patch.object(EnvSettingsSource, "__call__", return_value={
        "database_url": "sqlite+aiosqlite:///:memory:", "debug": False,
        "siliconflow_api_key": "", "doubao_api_key": "",
        "admin_token": "knowledge-test-admin",
    }),
    patch("loguru.logger.add", return_value=0),
    patch("loguru.logger.remove", return_value=None),
    patch.object(httpx.HTTPTransport, "handle_request", denied),
    patch.object(httpx.AsyncHTTPTransport, "handle_async_request", denied),
):
    from app.core.config import settings

    with patch.multiple(settings, database_url="sqlite+aiosqlite:///:memory:", debug=False):
        from app.api.v1 import admin
        from app.db.database import Base, get_db
        from app.db.models import (
            AuditLog, Ingredient, Recipe, RecipeEmbedding, RecipeIngredient, ReviewItem,
        )
        from app.services import embedding
        from tests import test_admin_regressions as helpers

from fastapi import FastAPI
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateIndex, CreateTable


ROOT = helpers.ROOT


def run_async(function):
    @wraps(function)
    def run(*args, **kwargs):
        return asyncio.run(function(*args, **kwargs))
    return run


def vector(axis=0, scale=1.0):
    values = [0.0] * 1024
    values[axis] = scale
    return values


@pytest.fixture(autouse=True)
def isolated_runtime(monkeypatch):
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", denied)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", denied)
    monkeypatch.setattr(DotEnvSettingsSource, "__call__", lambda self: {})
    monkeypatch.setattr(settings, "database_url", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(settings, "siliconflow_api_key", "not-a-real-key")
    monkeypatch.setattr(settings, "doubao_api_key", "")
    monkeypatch.setattr(settings, "embedding_base_url", "https://embedding.invalid/v1")
    monkeypatch.setattr(settings, "embedding_model", "BAAI/bge-m3")
    monkeypatch.setattr(settings, "admin_token", "knowledge-test-admin")
    monkeypatch.setattr(embedding, "logger", Mock())
    monkeypatch.setattr(embedding, "_embed", AsyncMock(side_effect=denied))


@pytest.fixture
def fake_embed(monkeypatch):
    async def generate(texts):
        return [vector(index % 2) for index, _ in enumerate(texts)]
    fake = AsyncMock(side_effect=generate)
    monkeypatch.setattr(embedding, "_embed", fake)
    return fake


async def seed_catalog(sessions, count=3):
    """前两道共享鸡蛋，其余使用米饭；所有记录只在调用方的隔离库中。"""
    egg = await helpers.seed_food(sessions)
    rice = await helpers.seed_food(sessions, name="米饭", aliases=["稻米"])
    async with sessions() as db:
        recipes = []
        for index in range(count):
            data = helpers.recipe_payload(name=f"测试菜谱-{index:02d}")
            data.pop("ingredients")
            for key in ("tags", "steps", "cookware"):
                data[key] = json.dumps(data[key], ensure_ascii=False)
            recipe = Recipe(**data, ingredients=[RecipeIngredient(
                ingredient_id=egg if index < 2 else rice, amount=120 + index, unit="g",
            )])
            db.add(recipe)
            recipes.append(recipe)
        await db.commit()
        return [recipe.id for recipe in recipes]


async def index_and_commit(sessions, ids=None, limit=32):
    async with sessions() as db:
        result = await embedding.index_recipes(db, ids, limit=limit)
        await db.commit()
        return result


async def snapshot(sessions):
    async with sessions() as db:
        versions = dict((await db.execute(select(Recipe.id, Recipe.knowledge_version))).all())
        records = (await db.scalars(select(RecipeEmbedding))).all()
        return versions, {
            row.recipe_id: (row.recipe_version, row.model_key, row.content_hash,
                            row.document, tuple(row.embedding))
            for row in records
        }


@pytest.mark.parametrize("dimensions", [0, 1, 1023, 1025])
def test_validate_rejects_wrong_dimensions(dimensions):
    with pytest.raises(ValueError, match="dimension"):
        embedding._validate_vectors({"data": [{"index": 0, "embedding": [1.0] * dimensions}]}, 1)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), True, "1", None])
def test_validate_rejects_non_finite_or_non_numeric_components(bad):
    values = vector()
    values[12] = bad
    with pytest.raises(ValueError):
        embedding._validate_vectors({"data": [{"index": 0, "embedding": values}]}, 1)


def test_validate_rejects_zero_vector_and_non_list_vector():
    for values in ([0.0] * 1024, tuple(vector())):
        with pytest.raises(ValueError):
            embedding._validate_vectors({"data": [{"index": 0, "embedding": values}]}, 1)


@pytest.mark.parametrize("rows,count", [([], 1), ([{}, {}], 1), ({}, 1), (None, 1)])
def test_validate_rejects_count_mismatch(rows, count):
    with pytest.raises(ValueError, match="count"):
        embedding._validate_vectors({"data": rows}, count)


@pytest.mark.parametrize("indices", [[0, 0], [-1, 1], [0, 2], [False, 1], [0.0, 1], ["0", 1]])
def test_validate_rejects_duplicate_missing_or_invalid_indices(indices):
    with pytest.raises(ValueError, match="index"):
        embedding._validate_vectors({"data": [
            {"index": index, "embedding": vector()} for index in indices
        ]}, 2)


def test_validate_restores_provider_order_and_normalizes_without_mutating_response():
    first = [3, 4] + [0] * 1022
    second = vector(1, -7)
    data = {"data": [{"index": 1, "embedding": second}, {"index": 0, "embedding": first}]}
    result = embedding._validate_vectors(data, 2)
    assert result[0] == pytest.approx([0.6, 0.8] + [0.0] * 1022)
    assert result[1] == vector(1, -1)
    assert all(math.isclose(sum(value * value for value in row), 1) for row in result)
    assert all(type(value) is float for row in result for value in row)
    assert first[:2] == [3, 4] and second[1] == -7


@run_async
async def test_document_contains_public_recipe_content_not_nutrition_or_private_data():
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions)
        async with sessions() as db:
            recipe = await db.scalar(embedding._recipe_query().where(Recipe.id == ids[0]))
            recipe.private_notes = "private-medical-marker"
            recipe.user_profile = {"weight_kg": 71, "user_id": "secret-user"}
            document = embedding.document_for(recipe)
            data = json.loads(document)
            assert set(data) == {
                "name", "category", "cuisine", "tags", "description", "minutes",
                "servings", "cookware", "ingredients", "steps",
            }
            assert data["name"] == "测试菜谱-00"
            assert data["ingredients"] == [{"name": "鸡蛋", "aliases": ["鸡子"], "amount": 120.0, "unit": "g"}]
            assert data["steps"] == ["打散鸡蛋", "蒸十分钟"]
            assert "private-medical-marker" not in document and "secret-user" not in document
            food = recipe.ingredients[0].ingredient
            food.kcal, food.sodium, food.source = 9999, 7777, "private-source-marker"
            recipe.image_url = "https://private.invalid/signed-image"
            assert embedding.document_for(recipe) == document
            food.aliases = '["新别名"]'
            assert embedding.content_hash(embedding.document_for(recipe)) != embedding.content_hash(document)


def test_document_is_stable_when_ingredient_relationship_order_changes():
    egg = Ingredient(name="鸡蛋", aliases='["鸡子"]')
    rice = Ingredient(name="米饭", aliases='["稻米"]')
    data = helpers.recipe_payload()
    data.pop("ingredients")
    for key in ("tags", "steps", "cookware"):
        data[key] = json.dumps(data[key], ensure_ascii=False)
    recipe = Recipe(**data, ingredients=[
        RecipeIngredient(ingredient=egg, amount=120, unit="g"),
        RecipeIngredient(ingredient=rice, amount=50, unit="g"),
    ])
    before = embedding.document_for(recipe)
    recipe.ingredients.reverse()
    assert embedding.document_for(recipe) == before
    recipe.ingredients[0].amount += 1
    assert embedding.document_for(recipe) != before


def test_model_key_binds_provider_model_document_version_and_dimensions(monkeypatch):
    original = embedding.model_key()
    assert len(original) == 64 and embedding.DIMENSIONS == 1024
    assert embedding.DOCUMENT_VERSION == "recipe-v1"
    monkeypatch.setattr(settings, "embedding_base_url", settings.embedding_base_url + "/")
    assert embedding.model_key() == original
    for target, name, value in (
        (settings, "embedding_base_url", "https://other-provider.invalid/v1"),
        (settings, "embedding_model", "other/bge-m3"),
        (embedding, "DOCUMENT_VERSION", "recipe-v2"),
        (embedding, "DIMENSIONS", 768),
    ):
        with monkeypatch.context() as local:
            local.setattr(target, name, value)
            assert embedding.model_key() != original


def test_model_ddl_has_pgvector_cosine_index_and_sqlite_json_variant():
    pg = str(CreateTable(RecipeEmbedding.__table__).compile(dialect=postgresql.dialect()))
    compatibility = str(CreateTable(RecipeEmbedding.__table__).compile(dialect=sqlite.dialect()))
    assert "VECTOR(1024)" in pg and "ON DELETE CASCADE" in pg
    assert "embedding JSON" in compatibility and "VECTOR" not in compatibility
    index = next(iter(RecipeEmbedding.__table__.indexes))
    sql = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert "USING hnsw" in sql and "vector_cosine_ops" in sql


@run_async
async def test_index_persists_across_sessions_and_duplicate_index_is_idempotent(fake_embed):
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions)
        result = await index_and_commit(sessions)
        assert result == {"indexed": 3, "failed": 0, "stale": 0, "remaining": 0}
        before = await snapshot(sessions)
        async with sessions() as db:
            status = await embedding.index_status(db)
            assert status == {"backend": "sqlite", "model": "BAAI/bge-m3", "dimensions": 1024,
                              "configured": True, "total": 3, "ready": 3, "pending": 0}
            for recipe_id in ids:
                record = await db.get(RecipeEmbedding, recipe_id)
                assert len(record.embedding) == 1024 and record.recipe_version == 1
                assert record.model_key == embedding.model_key()
                assert record.content_hash == embedding.content_hash(record.document)
            duplicate = await embedding.index_recipes(db, [ids[0], ids[0], *ids[1:]])
            assert duplicate == {"indexed": 0, "failed": 0, "stale": 0, "remaining": 0}
            await db.commit()
        assert await snapshot(sessions) == before
        fake_embed.assert_awaited_once()


@run_async
async def test_index_never_commits_and_caller_rollback_discards_generated_vectors(fake_embed, monkeypatch):
    async with helpers.sandbox() as (_, sessions):
        await seed_catalog(sessions)
        async with sessions() as db:
            monkeypatch.setattr(db, "commit", AsyncMock(side_effect=denied))
            assert (await embedding.index_recipes(db))["indexed"] == 3
            assert await db.scalar(select(func.count()).select_from(RecipeEmbedding)) == 3
            await db.rollback()
            db.commit.assert_not_awaited()
        assert (await snapshot(sessions))[1] == {}


@pytest.mark.parametrize("change", ["model", "provider", "document_version", "document", "recipe_version"])
@run_async
async def test_stale_identity_is_pending_and_reindex_replaces_single_row(change, fake_embed, monkeypatch):
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions, count=1)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        if change == "model":
            monkeypatch.setattr(settings, "embedding_model", "different/bge-m3")
        elif change == "provider":
            monkeypatch.setattr(settings, "embedding_base_url", "https://new.invalid/v1")
        elif change == "document_version":
            monkeypatch.setattr(embedding, "DOCUMENT_VERSION", "recipe-v2")
        else:
            async with sessions() as db:
                values = {"steps": '["烤二十分钟"]'} if change == "document" else {"knowledge_version": 2}
                await db.execute(update(Recipe).where(Recipe.id == ids[0]).values(**values))
                await db.commit()
        async with sessions() as db:
            status = await embedding.index_status(db)
            assert status["ready"] == 0 and status["pending"] == 1
        assert (await index_and_commit(sessions))["indexed"] == 1
        after = await snapshot(sessions)
        assert len(after[1]) == 1 and after[1] != before[1]
        async with sessions() as db:
            assert (await embedding.index_status(db))["ready"] == 1
        assert fake_embed.await_count == 2


@run_async
async def test_invalidation_deduplicates_ids_and_is_atomic_with_caller_rollback(fake_embed):
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        async with sessions() as db:
            await embedding.invalidate_recipes(db, [ids[0], ids[0], 999999])
            assert await db.get(RecipeEmbedding, ids[0]) is None
            assert await db.scalar(select(Recipe.knowledge_version).where(Recipe.id == ids[0])) == 2
            await db.rollback()
        assert await snapshot(sessions) == before
        async with sessions() as db:
            await embedding.invalidate_recipes(db, [])
            await embedding.invalidate_recipes(db, [ids[0], ids[0]])
            await db.commit()
        versions, records = await snapshot(sessions)
        assert versions == {ids[0]: 2, ids[1]: 1, ids[2]: 1}
        assert set(records) == set(ids[1:])


@pytest.mark.parametrize("change", ["version", "delete"])
@run_async
async def test_writeback_rechecks_version_and_does_not_resurrect_deleted_recipe(change, monkeypatch):
    """确定性模拟外部调用期间的改动；不宣称验证 SQLite 并发锁或 PG 隔离级别。"""
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions, count=1)
        async with sessions() as db:
            async def mutate_during_embed(texts):
                assert len(texts) == 1
                if change == "version":
                    await embedding.invalidate_recipes(db, ids)
                else:
                    await db.execute(delete(Recipe).where(Recipe.id.in_(ids)))
                return [vector()]
            monkeypatch.setattr(embedding, "_embed", AsyncMock(side_effect=mutate_during_embed))
            result = await embedding.index_recipes(db)
            assert result == {"indexed": 0, "failed": 0, "stale": 1, "remaining": 1}
            await db.commit()
        versions, records = await snapshot(sessions)
        assert not records
        assert versions == ({ids[0]: 2} if change == "version" else {})


@run_async
async def test_no_key_keeps_pending_and_does_not_call_embedding(monkeypatch):
    monkeypatch.setattr(settings, "siliconflow_api_key", "")
    async with helpers.sandbox() as (_, sessions):
        await seed_catalog(sessions)
        result = await index_and_commit(sessions)
        assert result == {"indexed": 0, "failed": 0, "stale": 0, "remaining": 3,
                          "reason": "embedding_not_configured"}
        async with sessions() as db:
            status = await embedding.index_status(db)
            assert status["configured"] is False and status["ready"] == 0 and status["pending"] == 3
        embedding._embed.assert_not_awaited()


@run_async
async def test_embedding_failure_leaves_pending_without_partial_vectors(monkeypatch):
    monkeypatch.setattr(embedding, "_embed", AsyncMock(return_value=None))
    async with helpers.sandbox() as (_, sessions):
        await seed_catalog(sessions)
        assert await index_and_commit(sessions) == {"indexed": 0, "failed": 3, "stale": 0, "remaining": 3}
        assert (await snapshot(sessions))[1] == {}


@run_async
async def test_batch_limit_counts_only_pending_and_chunks_requests(fake_embed):
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions, count=24)
        await index_and_commit(sessions, ids[:3])
        fake_embed.reset_mock()
        result = await index_and_commit(sessions, limit=18)
        assert result == {"indexed": 18, "failed": 0, "stale": 0, "remaining": 3}
        batches = [call.args[0] for call in fake_embed.await_args_list]
        assert [len(batch) for batch in batches] == [16, 2]
        assert [json.loads(doc)["name"] for batch in batches for doc in batch] == [
            f"测试菜谱-{index:02d}" for index in range(3, 21)
        ]
        assert set((await snapshot(sessions))[1]) == set(ids[:21])


@run_async
async def test_recipe_id_filter_and_empty_selection_do_not_index_other_recipes(fake_embed):
    async with helpers.sandbox() as (_, sessions):
        ids = await seed_catalog(sessions)
        assert (await index_and_commit(sessions, [ids[1], ids[1], 999999]))["indexed"] == 1
        assert set((await snapshot(sessions))[1]) == {ids[1]}
        assert await index_and_commit(sessions, []) == {"indexed": 0, "failed": 0, "stale": 0, "remaining": 0}
        fake_embed.assert_awaited_once()


class RecordingPG:
    """仅记录生产生成的 SQL，不连接 PostgreSQL，也不模拟真实向量排序。"""
    def __init__(self, ids=(22, 11), found=True):
        self.ids = ids
        self.found = found
        self.statements = []
        self.in_savepoint = False
        self.exited = False

    def get_bind(self):
        return SimpleNamespace(dialect=postgresql.dialect())

    @asynccontextmanager
    async def begin_nested(self):
        self.in_savepoint = True
        try:
            yield
        finally:
            self.in_savepoint = False
            self.exited = True

    async def execute(self, statement):
        assert self.in_savepoint
        self.statements.append(statement)
        return SimpleNamespace(first=lambda: (11,) if self.found else None)

    async def scalars(self, statement):
        assert self.in_savepoint
        self.statements.append(statement)
        return SimpleNamespace(all=lambda: list(self.ids))


@run_async
async def test_rank_compiled_pg_sql_preserves_hard_candidates_hash_model_version_and_cosine(fake_embed, monkeypatch):
    db = RecordingPG()
    docs = {11: "仅候选十一", 22: "仅候选二十二"}
    monkeypatch.setattr(embedding, "document_for", denied)
    monkeypatch.setattr(embedding, "index_recipes", AsyncMock(side_effect=denied))
    assert await embedding.rank_by_similarity(db, "清淡晚餐", docs) == [22, 11]
    fake_embed.assert_awaited_once_with(["清淡晚餐"])
    assert db.exited and len(db.statements) == 2
    for statement in db.statements:
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert "JOIN recipes ON recipes.id = recipe_embeddings.recipe_id" in sql
        assert "recipe_embeddings.recipe_version = recipes.knowledge_version" in sql
        assert "recipe_embeddings.model_key =" in sql
        assert "(recipe_embeddings.recipe_id, recipe_embeddings.content_hash) IN" in sql
        assert embedding.model_key() in compiled.params.values()
        assert [(rid, embedding.content_hash(doc)) for rid, doc in docs.items()] in compiled.params.values()
    ranked = db.statements[-1].compile(dialect=postgresql.dialect())
    assert "ORDER BY recipe_embeddings.embedding <=>" in str(ranked)
    assert str(ranked).endswith(", recipe_embeddings.recipe_id")
    assert vector() in ranked.params.values()
    assert "LIMIT" in str(db.statements[0].compile(dialect=postgresql.dialect()))
    embedding.index_recipes.assert_not_awaited()


@pytest.mark.parametrize("reason", ["sqlite", "empty_docs", "no_key", "no_ready", "embedding_failed"])
@run_async
async def test_rank_falls_back_without_generating_documents(reason, monkeypatch):
    db = RecordingPG(found=reason != "no_ready")
    docs = {} if reason == "empty_docs" else {11: "已过滤候选"}
    if reason == "sqlite":
        db.get_bind = lambda: SimpleNamespace(dialect=sqlite.dialect())
    if reason == "no_key":
        monkeypatch.setattr(settings, "siliconflow_api_key", "")
    if reason == "embedding_failed":
        monkeypatch.setattr(embedding, "_embed", AsyncMock(return_value=None))
    monkeypatch.setattr(embedding, "document_for", denied)
    assert await embedding.rank_by_similarity(db, "查询", docs) is None
    if reason == "embedding_failed":
        embedding._embed.assert_awaited_once_with(["查询"])
    else:
        embedding._embed.assert_not_awaited()
    assert len(db.statements) == (1 if reason in {"no_ready", "embedding_failed"} else 0)


class FailingPGFacade:
    """借用真实 Session 保存点测试降级契约；SQLite 不是 PG 事务验收。"""
    def __init__(self, db, fail_at):
        self.db, self.fail_at = db, fail_at

    def get_bind(self):
        return SimpleNamespace(dialect=postgresql.dialect())

    def begin_nested(self):
        return self.db.begin_nested()

    async def execute(self, statement):
        if self.fail_at == "probe":
            return await self.db.execute(text("SELECT missing_knowledge_test_column FROM recipe_embeddings"))
        return await self.db.execute(statement)

    async def scalars(self, statement):
        return await self.db.scalars(text("SELECT missing_knowledge_test_column FROM recipe_embeddings"))


@pytest.mark.parametrize("fail_at", ["probe", "rank"])
@run_async
async def test_sqlalchemy_error_rolls_back_savepoint_not_callers_transaction(fail_at, fake_embed):
    async with helpers.sandbox() as (_, sessions):
        await seed_catalog(sessions, count=1)
        await index_and_commit(sessions)
        fake_embed.reset_mock()
        async with sessions() as db:
            recipe = await db.scalar(embedding._recipe_query())
            docs = {recipe.id: embedding.document_for(recipe)}
            db.add(AuditLog(action="before-vector-fallback"))
            await db.flush()  # SQLite 也开启外层写事务，避免驱动的延迟 BEGIN 干扰。
            statements = []
            listener = lambda conn, cursor, statement, parameters, context, many: statements.append(statement)
            event.listen(db.get_bind(), "before_cursor_execute", listener)
            try:
                assert await embedding.rank_by_similarity(FailingPGFacade(db, fail_at), "查询", docs) is None
                assert db.is_active and db.in_transaction()
                assert await db.scalar(select(func.count()).select_from(Recipe)) == 1
                db.add(AuditLog(action="after-vector-fallback"))
                await db.commit()
            finally:
                event.remove(db.get_bind(), "before_cursor_execute", listener)
            assert any(sql.startswith("SAVEPOINT") for sql in statements)
            assert any(sql.startswith("ROLLBACK TO SAVEPOINT") for sql in statements)
        async with sessions() as db:
            assert set((await db.scalars(select(AuditLog.action))).all()) == {
                "before-vector-fallback", "after-vector-fallback",
            }
        assert fake_embed.await_count == (1 if fail_at == "rank" else 0)


@run_async
async def test_knowledge_routes_require_admin_and_read_status_without_embedding():
    async with helpers.sandbox() as (client, sessions):
        await seed_catalog(sessions)
        for headers in ({}, {"X-Admin-Token": "wrong"}):
            client.headers.pop("X-Admin-Token", None)
            assert (await client.get(f"{ROOT}/knowledge", headers=headers)).status_code == 401
            assert (await client.post(f"{ROOT}/knowledge/reindex", json={}, headers=headers)).status_code == 401
        client.headers["X-Admin-Token"] = settings.admin_token
        response = await client.get(f"{ROOT}/knowledge")
        assert response.status_code == 200
        assert response.json() == {"backend": "sqlite", "model": "BAAI/bge-m3", "dimensions": 1024,
                                   "configured": True, "total": 3, "ready": 0, "pending": 3}
        response = await client.post(f"{ROOT}/knowledge/reindex", json={"limit": 16})
        assert response.status_code == 409 and "PostgreSQL" in response.text
        assert await helpers.count_rows(sessions, AuditLog) == 0
        embedding._embed.assert_not_awaited()


@pytest.mark.parametrize("payload", [{"limit": 0}, {"limit": 33}, {"recipe_ids": list(range(101))}])
@run_async
async def test_reindex_rejects_unbounded_request(payload):
    async with helpers.sandbox() as (client, _):
        assert (await client.post(f"{ROOT}/knowledge/reindex", json=payload)).status_code == 422


@run_async
async def test_unconfigured_postgresql_reindex_returns_503_before_database_writes(monkeypatch):
    monkeypatch.setattr(settings, "siliconflow_api_key", "")
    app = FastAPI()
    app.include_router(admin.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: RecordingPG()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://isolated.test") as client:
        response = await client.post(f"{ROOT}/knowledge/reindex", json={}, headers={"X-Admin-Token": settings.admin_token})
    assert response.status_code == 503 and "bge-m3" in response.text
    embedding._embed.assert_not_awaited()


@run_async
async def test_draft_and_rejection_preserve_vectors_approval_invalidates_only_target(fake_embed):
    async with helpers.sandbox() as (client, sessions):
        ids = await seed_catalog(sessions)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        fake_embed.reset_mock()
        response = await client.put(f"{ROOT}/recipes/{ids[0]}", json={"name": "待审核新菜名"})
        assert response.status_code == 200
        review_id = response.json()["review_id"]
        assert await snapshot(sessions) == before
        rejected = await client.post(f"{ROOT}/review/{review_id}/decide", json={"status": "rejected"})
        assert rejected.status_code == 200
        assert await snapshot(sessions) == before
        response = await client.put(f"{ROOT}/recipes/{ids[0]}", json={"name": "正式新菜名"})
        approved = await helpers.approve(client, response.json()["review_id"])
        assert approved.status_code == 200, approved.text
        assert approved.json()["knowledge_index"]["reason"] == "postgresql_required"
        versions, records = await snapshot(sessions)
        assert versions == {ids[0]: 2, ids[1]: 1, ids[2]: 1}
        assert set(records) == set(ids[1:])
        assert all(records[rid] == before[1][rid] for rid in ids[1:])
        fake_embed.assert_not_awaited()


@run_async
async def test_ingredient_approval_invalidates_all_references_not_unrelated_recipes(fake_embed):
    async with helpers.sandbox() as (client, sessions):
        ids = await seed_catalog(sessions)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        fake_embed.reset_mock()
        submitted = await client.post(f"{ROOT}/ingredients", json=helpers.ingredient_payload(aliases=["蛋", "鸡子"]))
        assert submitted.status_code == 200
        assert await snapshot(sessions) == before
        approved = await helpers.approve(client, submitted.json()["review_id"], ack_warnings=True)
        assert approved.status_code == 200, approved.text
        versions, records = await snapshot(sessions)
        assert versions == {ids[0]: 2, ids[1]: 2, ids[2]: 1}
        assert records == {ids[2]: before[1][ids[2]]}
        fake_embed.assert_not_awaited()


@run_async
async def test_approval_failure_after_invalidation_rolls_back_recipe_review_and_vector(fake_embed, monkeypatch):
    async with helpers.sandbox() as (client, sessions):
        ids = await seed_catalog(sessions, count=1)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        submitted = await client.put(f"{ROOT}/recipes/{ids[0]}", json={"name": "不可提交的名称"})
        review_id = submitted.json()["review_id"]
        original = embedding.invalidate_recipes

        async def fail_after_invalidation(db, recipe_ids):
            await original(db, recipe_ids)
            raise SQLAlchemyError("deliberate isolated approval failure")

        monkeypatch.setattr(embedding, "invalidate_recipes", fail_after_invalidation)
        with pytest.raises(SQLAlchemyError, match="isolated approval failure"):
            await helpers.approve(client, review_id)
        assert await snapshot(sessions) == before
        async with sessions() as db:
            assert (await db.get(ReviewItem, review_id)).status == "pending"
            assert (await db.get(Recipe, ids[0])).name == "测试菜谱-00"
            assert not await db.scalar(select(AuditLog).where(AuditLog.action == "review.approved"))


@run_async
async def test_delete_explicitly_removes_vector_before_recipe_and_preserves_other_vectors(fake_embed):
    async with helpers.sandbox() as (client, sessions):
        ids = await seed_catalog(sessions)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        statements = []
        async with sessions() as db:
            engine = db.get_bind()
        listener = lambda conn, cursor, statement, parameters, context, many: statements.append(statement)
        event.listen(engine, "before_cursor_execute", listener)
        try:
            response = await client.delete(f"{ROOT}/recipes/{ids[0]}")
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        assert response.status_code == 200
        vector_delete = next(i for i, sql in enumerate(statements) if sql.startswith("DELETE FROM recipe_embeddings"))
        recipe_delete = next(i for i, sql in enumerate(statements) if sql.startswith("DELETE FROM recipes "))
        assert vector_delete < recipe_delete  # 不能仅靠 SQLite 的 FK cascade 假装覆盖显式删除。
        versions, records = await snapshot(sessions)
        assert set(versions) == set(ids[1:])
        assert records == {rid: before[1][rid] for rid in ids[1:]}
        assert (await client.delete(f"{ROOT}/recipes/{ids[0]}")).status_code == 404


@pytest.mark.parametrize("index_fails", [False, True])
@run_async
async def test_pg_approval_indexes_after_commit_and_index_failure_does_not_undo_approval(index_fails, fake_embed, monkeypatch):
    """PG 分支的事务顺序契约桩；底层仍为内存 SQLite，不宣称真实 PG 验收。"""
    async with helpers.sandbox() as (client, sessions):
        ids = await seed_catalog(sessions, count=1)
        await index_and_commit(sessions)
        submitted = await client.put(f"{ROOT}/recipes/{ids[0]}", json={"name": "提交后索引"})
        review_id = submitted.json()["review_id"]
        app = client._transport.app

        class PostgreSQLBranch:
            def __init__(self, db):
                self.db = db

            def __getattr__(self, name):
                return getattr(self.db, name)

            def get_bind(self):
                return SimpleNamespace(dialect=postgresql.dialect())

        async def isolated_pg_branch():
            async with sessions() as db:
                try:
                    yield PostgreSQLBranch(db)
                    await db.commit()
                except Exception:
                    await db.rollback()
                    raise

        app.dependency_overrides[get_db] = isolated_pg_branch
        observed = []

        async def index_after_commit(db, recipe_ids):
            assert not db.db.in_transaction()
            async with sessions() as observer:
                assert (await observer.get(ReviewItem, review_id)).status == "approved"
                assert (await observer.get(Recipe, ids[0])).knowledge_version == 2
                assert await observer.get(RecipeEmbedding, ids[0]) is None
            observed.append(recipe_ids)
            if index_fails:
                raise SQLAlchemyError("isolated postcommit index failure")
            return {"indexed": 1, "failed": 0, "stale": 0, "remaining": 0}

        monkeypatch.setattr(embedding, "index_recipes", AsyncMock(side_effect=index_after_commit))
        response = await helpers.approve(client, review_id)
        assert response.status_code == 200, response.text
        assert observed == [ids]
        result = response.json()["knowledge_index"]
        if index_fails:
            assert result["reason"] == "index_failed_retry_required"
        else:
            assert result["indexed"] == 1
        async with sessions() as db:
            assert (await db.get(Recipe, ids[0])).name == "提交后索引"
            assert (await db.get(ReviewItem, review_id)).status == "approved"
