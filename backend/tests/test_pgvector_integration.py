"""显式 opt-in 的本机专用 PG 验收；默认 skip，绝不把离线测试计作 PG 通过。

仅 SHIHENG_TEST_POSTGRES_URL 可启用真实连接，目标必须为本机 *_test 数据库。
扩展须预先存在；每例仅创建/删除自己随机生成的 schema，不安装扩展、不运行迁移。
"""
import os
import re
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

# 导入此模块时也先执行离线 helper 的 dotenv / 内存默认引擎 / logger 保护。
from tests.test_knowledge_regressions import (
    AuditLog, Base, FailingPGFacade, Recipe, RecipeEmbedding, denied, embedding,
    fake_embed, index_and_commit, isolated_runtime, run_async, seed_catalog,
    snapshot, vector,
)
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


PG_URL = os.environ.get("SHIHENG_TEST_POSTGRES_URL", "")
real_pg_only = pytest.mark.skipif(
    not PG_URL,
    reason="未显式设置专用本机 SHIHENG_TEST_POSTGRES_URL；真实 PostgreSQL/pgvector 验收未执行，不算通过",
)


def checked_test_url(raw):
    """先验证再构造引擎；拒绝查询串覆盖主机、业务库、远程地址及其它驱动。"""
    try:
        url = make_url(raw)
        if (
            url.drivername != "postgresql+asyncpg"
            or url.host not in {"127.0.0.1", "localhost", "::1"}
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*_test", url.database or "")
            or url.query
            or (url.port is not None and not 1 <= url.port <= 65535)
        ):
            raise ValueError
    except Exception:
        # 不把含凭据的 URL 带进报错信息。
        raise ValueError("真实 PG 测试仅接受无查询参数的本机 postgresql+asyncpg 专用 *_test 数据库") from None
    return url


@asynccontextmanager
async def pg_sandbox():
    url = checked_test_url(PG_URL)
    schema = "knowledge_test_" + uuid4().hex
    assert re.fullmatch(r"knowledge_test_[0-9a-f]{32}", schema)
    engine = create_async_engine(url, connect_args={
        "server_settings": {"search_path": f'"{schema}",public'},
    })
    created = False
    try:
        async with engine.begin() as connection:
            assert await connection.scalar(text("SELECT current_database()")) == url.database
            assert await connection.scalar(text(
                "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )), "专用测试数据库必须预先安装 vector 扩展；测试不会安装扩展"
            exists = await connection.scalar(text(
                "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = :schema)"
            ), {"schema": schema})
            assert not exists, "拒绝复用或删除已存在的 schema"
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        async with engine.begin() as connection:
            assert await connection.scalar(text("SELECT current_schema()")) == schema
            # 禁用 checkfirst，避免 public 中的同名表被搜索路径误判为本 schema 表。
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, checkfirst=False))
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        try:
            if created:
                async with engine.begin() as connection:
                    # schema 由本例 UUID 生成且本例确认创建；绝不清理 public 或数据库。
                    await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            await engine.dispose()


@pytest.mark.parametrize("raw", [
    "postgresql+asyncpg://tester@127.0.0.1/shiheng",
    "postgresql+asyncpg://tester@127.0.0.1/postgres",
    "postgresql+asyncpg://tester@192.0.2.1/knowledge_test",
    "postgresql+asyncpg://tester@example.invalid/knowledge_test",
    "postgresql+asyncpg://tester@127.0.0.1/knowledge_test?host=example.invalid",
    "postgresql+asyncpg://tester@127.0.0.1/knowledge_test?options=-csearch_path=public",
    "postgresql+psycopg://tester@localhost/knowledge_test",
    "sqlite+aiosqlite:///:memory:",
    "postgresql+asyncpg://tester@localhost:0/knowledge_test",
    "postgresql+asyncpg://tester@localhost/knowledge_test/other",
    "not-a-url",
])
def test_opt_in_url_guard_rejects_unsafe_targets_without_connecting(raw):
    with pytest.raises(ValueError, match="专用"):
        checked_test_url(raw)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_opt_in_url_guard_accepts_only_explicit_local_test_database(host):
    url = checked_test_url(f"postgresql+asyncpg://tester@{host}:55432/knowledge_test")
    assert url.database == "knowledge_test" and not url.query


@real_pg_only
@run_async
async def test_real_postgresql_pgvector_order_filters_and_cross_session_persistence(fake_embed, monkeypatch):
    async with pg_sandbox() as sessions:
        ids = await seed_catalog(sessions, count=7)
        near = [0.8, 0.6] + [0.0] * 1022
        by_name = {
            "测试菜谱-00": vector(1),
            "测试菜谱-01": near,
            "测试菜谱-02": near,
            **{f"测试菜谱-{i:02d}": vector() for i in range(3, 7)},
        }

        async def document_vectors(documents):
            import json
            return [by_name[json.loads(document)["name"]] for document in documents]

        fake_embed.side_effect = document_vectors
        assert (await index_and_commit(sessions))["indexed"] == 7
        async with sessions() as db:
            recipes = (await db.scalars(embedding._recipe_query())).all()
            docs = {recipe.id: embedding.document_for(recipe) for recipe in recipes if recipe.id != ids[3]}
            # 最相似向量不能突破候选集合，也不能使用过期模型、正文哈希或版本。
            await db.execute(update(RecipeEmbedding).where(RecipeEmbedding.recipe_id == ids[4]).values(model_key="0" * 64))
            await db.execute(update(RecipeEmbedding).where(RecipeEmbedding.recipe_id == ids[5]).values(content_hash="f" * 64))
            await db.execute(update(Recipe).where(Recipe.id == ids[6]).values(knowledge_version=2))
            await db.commit()
        async with sessions() as db:
            record = await db.get(RecipeEmbedding, ids[1])
            assert list(record.embedding) == pytest.approx(near)
            status = await embedding.index_status(db)
            assert status["backend"] == "postgresql" and status["ready"] == 4 and status["pending"] == 3
        fake_embed.reset_mock()
        fake_embed.side_effect = None
        fake_embed.return_value = [vector()]
        monkeypatch.setattr(embedding, "document_for", denied)
        monkeypatch.setattr(embedding, "index_recipes", denied)
        async with sessions() as db:
            assert await embedding.rank_by_similarity(db, "真实 PG 中的假查询向量", docs) == [ids[1], ids[2], ids[0]]
        fake_embed.assert_awaited_once_with(["真实 PG 中的假查询向量"])


@real_pg_only
@run_async
async def test_real_postgresql_vector_transactions_and_aborted_savepoint_fallback(fake_embed):
    async with pg_sandbox() as sessions:
        ids = await seed_catalog(sessions, count=1)
        await index_and_commit(sessions)
        before = await snapshot(sessions)
        async with sessions() as db:
            await embedding.invalidate_recipes(db, ids)
            assert await db.get(RecipeEmbedding, ids[0]) is None
            await db.rollback()
        assert await snapshot(sessions) == before
        async with sessions() as db:
            recipe = await db.scalar(embedding._recipe_query())
            docs = {recipe.id: embedding.document_for(recipe)}
            db.add(AuditLog(action="pg-before-savepoint"))
            await db.flush()
            # 在真正 PG 上执行无效列查询，制造 transaction-aborted 状态；
            # 生产 rank_by_similarity 必须 rollback 到保存点，不能破坏外层写事务。
            assert await embedding.rank_by_similarity(FailingPGFacade(db, "rank"), "查询", docs) is None
            assert db.is_active
            assert await db.scalar(select(func.count()).select_from(Recipe)) == 1
            db.add(AuditLog(action="pg-after-savepoint"))
            await db.commit()
        async with sessions() as db:
            assert set((await db.scalars(select(AuditLog.action))).all()) == {
                "pg-before-savepoint", "pg-after-savepoint",
            }
            await embedding.invalidate_recipes(db, ids)
            await db.commit()
        assert (await snapshot(sessions))[1] == {}
        async with sessions() as db:
            assert (await embedding.index_recipes(db))["indexed"] == 1
            await db.rollback()
        assert (await snapshot(sessions))[1] == {}
        await index_and_commit(sessions)
        async with sessions() as db:
            assert (await embedding.index_status(db))["ready"] == 1
            await db.execute(delete(Recipe).where(Recipe.id.in_(ids)))
            await db.commit()
        assert await snapshot(sessions) == ({}, {})
