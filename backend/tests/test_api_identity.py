"""独立 API 身份与确认契约测试；不加载 .env，仅使用内存/临时 SQLite，不联网。"""
import asyncio
import base64
import json
import os
from pathlib import Path
import socket
import sqlite3
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from pydantic_settings.sources import DotEnvSettingsSource
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# 必须在导入应用配置之前屏蔽 dotenv 源，环境中也只注入测试值。
with patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}), patch.dict(
    os.environ,
    {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "JWT_SECRET_KEY": "identity-test-secret-not-for-production",
        "JWT_EXPIRE_DAYS": "7",
        "WECHAT_APPID": "",
        "WECHAT_SECRET": "",
        "DOUBAO_API_KEY": "",
        "SILICONFLOW_API_KEY": "",
        "DEBUG": "false",
    },
):
    from app.agents import orchestrator, recipe_agent
    from app.api.deps import current_user
    from app.api.v1 import agent, auth, diary, favorites, kitchen, profile, recommend
    from app.core.config import settings
    from app.db import database
    from app.db.database import Base, get_db
    from app.db.models import (
        CallLog, ChatSession, Ingredient, MealLog, Recipe, RecipeFeedback,
        RecipeIngredient, UserProfile,
    )
    from app.services import auth as auth_service
    from app.services.profile import compute_targets, get_profile


@pytest.fixture(autouse=True)
def isolated_settings_and_network(monkeypatch):
    monkeypatch.setattr(settings, "wechat_appid", "")
    monkeypatch.setattr(settings, "wechat_secret", "")
    monkeypatch.setattr(settings, "jwt_secret_key", "identity-test-secret-not-for-production")
    monkeypatch.setattr(settings, "jwt_expire_days", 7)
    monkeypatch.setattr(recipe_agent.doubao, "api_key", "")
    original_send = httpx.AsyncClient.send

    async def no_network(self, request, *args, **kwargs):
        assert isinstance(self._transport, (httpx.ASGITransport, httpx.MockTransport)), "禁止联网"
        return await original_send(self, request, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", no_network)


@pytest.fixture
def run_api(monkeypatch):
    def run(scenario, *, user=None):
        async def execute():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            monkeypatch.setattr(database, "AsyncSessionLocal", factory)
            monkeypatch.setattr(orchestrator, "AsyncSessionLocal", factory)
            app = FastAPI()
            for module in (auth, agent, profile, diary, favorites, recommend, kitchen):
                app.include_router(module.router, prefix="/api/v1")

            async def memory_db():
                async with factory() as db:
                    try:
                        yield db
                        await db.commit()
                    except Exception:
                        await db.rollback()
                        raise

            app.dependency_overrides[get_db] = memory_db
            if user is not None:
                app.dependency_overrides[current_user] = lambda: user
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                    await scenario(client, factory)
            finally:
                app.dependency_overrides.clear()
                await engine.dispose()

        asyncio.run(execute())

    return run


@pytest.fixture
def run_profile_db(monkeypatch, tmp_path):
    database_path = tmp_path / "profiles.sqlite3"
    original_connect = sqlite3.connect

    def temporary_only(database, *args, **kwargs):
        assert Path(database).resolve() == database_path.resolve(), "禁止打开非测试数据库"
        return original_connect(database, *args, **kwargs)

    def no_network(*args, **kwargs):
        raise AssertionError("禁止联网")

    monkeypatch.setattr(sqlite3, "connect", temporary_only)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", temporary_only)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(httpx.Client, "send", no_network)

    def run(scenario):
        async def execute():
            # 文件库使用独立连接，不能用共享单连接的 :memory:/StaticPool 掩盖竞争。
            engine = create_async_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
            factory = async_sessionmaker(engine, expire_on_commit=False)
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                await scenario(engine, factory)
            finally:
                await engine.dispose()

        asyncio.run(asyncio.wait_for(execute(), timeout=15))

    return run


@pytest.mark.parametrize("users", [("local", "local"), ("alice", "alice"), ("alice", "bob")])
@pytest.mark.parametrize("caller_work", [False, True])
@pytest.mark.parametrize("journal_mode", ["DELETE", "WAL"])
def test_get_profile_concurrent_creation(run_profile_db, users, caller_work, journal_mode):
    async def scenario(engine, factory):
        async with engine.connect() as conn:
            await conn.exec_driver_sql(f"PRAGMA journal_mode={journal_mode}")
        barrier = asyncio.Barrier(2)
        connections = []

        class RacingSession(AsyncSession):
            async def execute(self, statement, *args, **kwargs):
                result = await super().execute(statement, *args, **kwargs)
                if not self.info.get("profile_read"):
                    self.info["profile_read"] = True
                    assert statement.is_select
                    assert statement.column_descriptions[0]["entity"] is UserProfile
                    frozen = result.freeze()
                    assert frozen().scalar_one_or_none() is None
                    # 两个真实查询均读空后才放行，不伪造查询结果，也不靠 sleep 碰运气。
                    await asyncio.wait_for(barrier.wait(), timeout=5)
                    if caller_work:
                        self.add(MealLog(
                            user_id=self.info["user"], log_date="2026-01-01",
                            food_name=self.info["worker"],
                        ))
                        await self.flush()
                    return frozen()
                return result

        racing_factory = async_sessionmaker(engine, class_=RacingSession, expire_on_commit=False)

        async def create(user, worker):
            async with racing_factory(info={"user": user, "worker": worker}) as db:
                connection = await db.connection()
                connections.append(connection.sync_connection.connection.driver_connection)
                created = await get_profile(db, user)
                assert created.user_id == user
                assert created.age == 25 and created.goal == "maintain"
                assert (await get_profile(db, user)) is created
                # 必须在各自任务内提交，另一连接才能解除写锁并看到获胜行。
                await db.commit()
                return created.id

        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(create(user, str(i))) for i, user in enumerate(users)]
        ids = [task.result() for task in tasks]
        assert len(connections) == 2 and connections[0] is not connections[1]
        assert (ids[0] == ids[1]) == (users[0] == users[1])
        async with factory() as db:
            rows = (await db.execute(select(UserProfile))).scalars().all()
            assert len(rows) == len(set(users))
            assert {row.user_id: row.id for row in rows} == dict(zip(users, ids))
            logs = (await db.execute(select(MealLog))).scalars().all()
            assert {(row.user_id, row.food_name) for row in logs} == (
                {(user, str(i)) for i, user in enumerate(users)} if caller_work else set()
            )

    run_profile_db(scenario)


def test_get_profile_defaults_and_caller_transaction(run_profile_db):
    async def scenario(_, factory):
        async with factory() as db:
            reference = UserProfile(user_id="reference")
            db.add(reference)
            await db.commit()
        async with factory() as db:
            db.add(MealLog(user_id="local", log_date="2026-01-01", food_name="保留事务"))
            await db.flush()
            created = await get_profile(db)
            assert created.user_id == "local" and created.updated_at is not None
            for column in UserProfile.__table__.columns:
                if column.name not in {"id", "user_id", "updated_at"}:
                    assert getattr(created, column.name) == getattr(reference, column.name)
            assert compute_targets(created) == compute_targets(reference)
            assert (await db.execute(select(MealLog))).scalar_one().food_name == "保留事务"
            async with factory() as observer:
                assert (await observer.execute(
                    select(UserProfile).where(UserProfile.user_id == "local")
                )).scalar_one_or_none() is None
                assert (await observer.execute(select(MealLog))).scalar_one_or_none() is None
            await db.rollback()
        async with factory() as db:
            assert (await db.execute(select(UserProfile))).scalar_one().user_id == "reference"
            assert (await db.execute(select(MealLog))).scalar_one_or_none() is None
            created = await get_profile(db)
            created.age = 42
            created.dislikes = '["花生"]'
            await db.commit()
            same = await get_profile(db)
            assert same is created and same.age == 42 and same.dislikes == '["花生"]'

    run_profile_db(scenario)


def bearer(user):
    return {"Authorization": f"Bearer {auth_service.issue_token(user)}"}


def signed_payload(payload):
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{body}.{auth_service._sign(body)}"


def test_missing_header_is_local_only_in_development(run_api, monkeypatch):
    async def scenario(client, _):
        response = await client.get("/api/v1/auth/me")
        assert response.json()["user_id"] == "local"
        login = await client.post("/api/v1/auth/wx-login", json={})
        assert login.json()["mode"] == "dev"
        monkeypatch.setattr(settings, "wechat_appid", "test-app")
        monkeypatch.setattr(settings, "wechat_secret", "test-secret")
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await client.get("/api/v1/auth/me", headers=bearer("local"))).status_code == 401
        valid = await client.get("/api/v1/auth/me", headers=bearer("wx_test"))
        assert valid.json()["user_id"] == "wx_test"
    run_api(scenario)


@pytest.mark.parametrize("header", ["", "Bearer bad", "Basic abc", "Bearer", "raw.token", "Bearer a.b extra"])
def test_bad_header_never_falls_back_to_local(run_api, header):
    async def scenario(client, _):
        response = await client.get("/api/v1/auth/me", headers={"Authorization": header})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    run_api(scenario)


@pytest.mark.parametrize("payload", [
    [], {"uid": "alice", "exp": 100}, {"uid": "alice", "exp": "forever"},
    {"uid": ["alice"], "exp": 4102444800}, {"uid": "", "exp": 4102444800},
    {"uid": "alice", "exp": True},
])
def test_signed_malformed_and_expired_tokens_are_unauthorized(run_api, payload):
    async def scenario(client, _):
        response = await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {signed_payload(payload)}"}
        )
        assert response.status_code == 401
    run_api(scenario)


def test_token_expiry_boundary_and_unicode_signature(monkeypatch):
    monkeypatch.setattr(auth_service.time, "time", lambda: 100)
    assert auth_service.verify_token(signed_payload({"uid": "alice", "exp": 100})) is None
    assert auth_service.verify_token("body.非ASCII") is None
    assert auth_service.verify_token("x" * 4097) is None


@pytest.mark.parametrize("outcome,expected", [
    (auth_service.WechatLoginRejected("bad code"), 401),
    (auth_service.WechatServiceError("offline"), 502),
    (None, 502),
    ("openid-test", 200),
])
def test_configured_wechat_never_issues_local_on_failure(run_api, monkeypatch, outcome, expected):
    monkeypatch.setattr(settings, "wechat_appid", "test-app")
    monkeypatch.setattr(settings, "wechat_secret", "test-secret")

    async def exchange(code):
        assert code == "test-code"
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(auth_service, "exchange_code", exchange)

    async def scenario(client, _):
        missing = await client.post("/api/v1/auth/wx-login", json={})
        assert missing.status_code == 401
        response = await client.post("/api/v1/auth/wx-login", json={"code": "test-code"})
        assert response.status_code == expected
        body = response.json()
        if expected == 200:
            assert body["user_id"] == auth_service.user_id_from_openid(outcome)
            assert body["mode"] == "wx"
        else:
            assert "token" not in body and "user_id" not in body
    run_api(scenario)


@pytest.mark.parametrize("data,status,error", [
    ({"errcode": 40029}, 200, auth_service.WechatLoginRejected),
    ({"errcode": 40163}, 200, auth_service.WechatLoginRejected),
    ({"errcode": -1}, 200, auth_service.WechatServiceError),
    ({"errcode": 40125}, 200, auth_service.WechatServiceError),
    ({}, 200, auth_service.WechatServiceError),
    ([], 200, auth_service.WechatServiceError),
    ({}, 503, auth_service.WechatServiceError),
    ("invalid-json", 200, auth_service.WechatServiceError),
    ("timeout", 200, auth_service.WechatServiceError),
    ({"openid": "test-id"}, 200, None),
])
def test_exchange_service_classifies_errors_without_network(monkeypatch, data, status, error):
    monkeypatch.setattr(settings, "wechat_appid", "test-app")
    monkeypatch.setattr(settings, "wechat_secret", "test-secret")
    real_client = httpx.AsyncClient

    def respond(request):
        if data == "timeout":
            raise httpx.ReadTimeout("offline", request=request)
        if data == "invalid-json":
            return httpx.Response(status, text="not JSON")
        return httpx.Response(status, json=data)

    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs),
    )
    if error:
        with pytest.raises(error):
            asyncio.run(auth_service.exchange_code("test-code"))
    else:
        assert asyncio.run(auth_service.exchange_code("test-code")) == "test-id"


@pytest.mark.parametrize("method,path,payload", [
    ("GET", "/me/profile", None), ("PUT", "/me/profile", {}),
    ("GET", "/me/targets", None), ("GET", "/me/export", None), ("DELETE", "/me", None),
    ("POST", "/me/target-decision", {"action": "browse"}),
    ("GET", "/diary", None), ("POST", "/diary", {}),
    ("GET", "/diary/day", None), ("GET", "/diary/stats", None), ("DELETE", "/diary/1", None),
    ("GET", "/favorites", None), ("POST", "/favorites", {"recipe_id": 1}),
    ("POST", "/feedback", {"recipe_id": 1}), ("GET", "/recipes/1/feedback", None),
    ("POST", "/recommend", {}), ("POST", "/recommend/chat", {"message": "清淡菜"}),
    ("POST", "/match/by-ingredients", {"items": []}),
    ("POST", "/analyze/text", {"text": "鸡蛋100克"}),
    ("POST", "/analyze/text/confirm", {"items": [{"name": "鸡蛋", "grams": 100}]}),
    ("POST", "/recipes/1/interpret", None), ("POST", "/chat", {"message": "清淡菜"}),
    ("POST", "/chat/resume", {"session_id": "s"}), ("GET", "/sessions", None),
])
def test_all_protected_routes_use_shared_identity(run_api, method, path, payload):
    async def scenario(client, _):
        response = await client.request(
            method, "/api/v1" + path, json=payload, headers={"Authorization": "Bearer invalid"}
        )
        assert response.status_code == 401, response.text
    run_api(scenario)


@pytest.mark.parametrize("path,exception,status", [
    ("/chat", PermissionError("other owner"), 403),
    ("/chat/resume", PermissionError("other owner"), 403),
    ("/chat/resume", ValueError("no pending interrupt"), 409),
    ("/chat/resume", ValueError("invalid internal data"), 500),
    ("/chat/resume", RuntimeError("backend failed"), 500),
])
def test_chat_error_contract(run_api, monkeypatch, path, exception, status):
    async def fail(*args, **kwargs):
        assert kwargs["user_id"] == "alice"
        raise exception

    monkeypatch.setattr(agent, "run_agent" if path == "/chat" else "resume_agent", fail)

    async def scenario(client, _):
        response = await client.post(
            "/api/v1" + path, json={"message": "清淡菜", "session_id": "owned-by-bob", "answer": {}}
        )
        assert response.status_code == status
    run_api(scenario, user="alice")


def test_chat_resume_and_sessions_pass_current_user(run_api, monkeypatch):
    async def resume(session_id, answer, user_id):
        assert (session_id, answer, user_id) == ("alice-session", {}, "alice")
        return {"session_id": session_id, "reply": "继续"}

    async def sessions(user_id):
        assert user_id == "alice"
        return [{"session_id": "alice-session"}]

    monkeypatch.setattr(agent, "resume_agent", resume)
    monkeypatch.setattr(agent, "list_sessions", sessions)

    async def scenario(client, _):
        response = await client.post("/api/v1/chat/resume", json={"session_id": "alice-session"})
        assert response.status_code == 200
        assert (await client.get("/api/v1/sessions")).json()["sessions"] == [{"session_id": "alice-session"}]
    run_api(scenario, user="alice")


def test_profile_diary_feedback_and_delete_are_user_scoped(run_api, monkeypatch):
    cleaned = []

    async def clean(user_id):
        cleaned.append(user_id)

    monkeypatch.setattr(orchestrator, "delete_user_sessions", clean, raising=False)

    async def scenario(client, factory):
        async with factory() as db:
            db.add(Recipe(id=1, name="测试菜"))
            for user, age in (("alice", 31), ("bob", 47)):
                db.add_all([
                    UserProfile(user_id=user, age=age),
                    MealLog(user_id=user, log_date="2026-01-01", food_name=user, grams=100),
                    RecipeFeedback(user_id=user, recipe_id=1, favorite=(user == "alice")),
                    ChatSession(user_id=user, session_id=f"{user}-session"),
                    CallLog(user_id=user, trace_id=f"{user}-trace", input_text="private"),
                ])
            await db.commit()
        for user, age in (("alice", 31), ("bob", 47)):
            response = await client.get("/api/v1/me/profile", headers=bearer(user))
            assert response.json()["age"] == age
            logs = await client.get("/api/v1/diary?start=2026-01-01&end=2026-01-01", headers=bearer(user))
            assert len(logs.json()["entries"]) == 1
            feedback = await client.get("/api/v1/recipes/1/feedback", headers=bearer(user))
            assert feedback.json()["favorite"] is (user == "alice")
        async with factory() as db:
            bob_log = (await db.execute(select(MealLog).where(MealLog.user_id == "bob"))).scalar_one()
            bob_id = bob_log.id
        assert (await client.delete(f"/api/v1/diary/{bob_id}", headers=bearer("alice"))).status_code == 404
        response = await client.delete("/api/v1/me", headers=bearer("alice"))
        assert response.status_code == 200, response.text
        assert response.json()["deleted"]["call_logs"] == 1
        assert cleaned == ["alice"]
        async with factory() as db:
            for model in (UserProfile, MealLog, RecipeFeedback, ChatSession, CallLog):
                rows = (await db.execute(select(model))).scalars().all()
                assert len(rows) == 1 and rows[0].user_id == "bob"
    run_api(scenario)


def test_real_session_ownership_and_checkpoint_cleanup(run_api, monkeypatch):
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(orchestrator.AgentState)
    graph.add_node("retain", lambda state: state)
    graph.add_edge(START, "retain")
    graph.add_edge("retain", END)
    isolated_graph = graph.compile(checkpointer=MemorySaver())
    monkeypatch.setattr(orchestrator, "GRAPH", isolated_graph)

    async def scenario(client, factory):
        async with factory() as db:
            db.add_all([
                ChatSession(user_id="alice", session_id="alice-indexed"),
                ChatSession(user_id="bob", session_id="bob-indexed"),
            ])
            await db.commit()
        for user, session in (("alice", "alice-indexed"), ("alice", "alice-memory"), ("bob", "bob-indexed")):
            await isolated_graph.ainvoke(
                {"user_id": user, "session_id": session},
                {"configurable": {"thread_id": session}},
            )
        for path in ("/chat", "/chat/resume"):
            response = await client.post(
                "/api/v1" + path, headers=bearer("alice"),
                json={"message": "清淡菜", "session_id": "bob-indexed"},
            )
            assert response.status_code == 403, response.text
        no_pending = await client.post(
            "/api/v1/chat/resume", headers=bearer("alice"), json={"session_id": "alice-indexed"}
        )
        assert no_pending.status_code == 409
        listed = await client.get("/api/v1/sessions", headers=bearer("alice"))
        assert [row["session_id"] for row in listed.json()["sessions"]] == ["alice-indexed"]
        deleted = await client.delete("/api/v1/me", headers=bearer("alice"))
        assert deleted.status_code == 200, deleted.text
        for session in ("alice-indexed", "alice-memory"):
            snapshot = await isolated_graph.aget_state({"configurable": {"thread_id": session}})
            assert not snapshot.values
        bob = await isolated_graph.aget_state({"configurable": {"thread_id": "bob-indexed"}})
        assert bob.values["user_id"] == "bob"
    run_api(scenario)


def test_recommend_and_legacy_chat_use_current_profile(run_api, monkeypatch):
    seen = []

    async def recipes(req, db, *, tags, targets=None, user_id):
        assert user_id == "alice"
        assert tags["dislikes"] == ["花生"]
        seen.append(user_id)
        return []

    async def parse(_):
        return {"conditions": {"taste": "清淡"}, "need_clarify": False}

    monkeypatch.setattr(recommend, "recommend_recipes", recipes)
    monkeypatch.setattr(recipe_agent, "recommend_recipes", recipes)
    monkeypatch.setattr(recipe_agent, "_parse_intent", parse)
    monkeypatch.setattr(recipe_agent.doubao, "api_key", "fake-test-only")

    async def scenario(client, factory):
        async with factory() as db:
            db.add_all([
                UserProfile(user_id="alice", dislikes='["花生"]'),
                UserProfile(user_id="local", dislikes='["鸡蛋"]'),
            ])
            await db.commit()
        response = await client.post("/api/v1/recommend", json={"use_llm": False})
        assert response.status_code == 200, response.text
        legacy = await client.post("/api/v1/recommend/chat", json={"message": "清淡家常菜"})
        assert legacy.status_code == 200, legacy.text
        assert seen == ["alice", "alice"]
    run_api(scenario, user="alice")


@pytest.mark.parametrize("change", [
    {"servings": 0}, {"servings": -1}, {"servings": 1.5}, {"servings": True}, {"servings": 101},
    {"name": " "}, {"name": "菜" * 201}, {"items": []},
    {"items": [{"name": " ", "grams": 100}]},
    {"items": [{"name": "蛋" * 101, "grams": 100}]},
    {"items": [{"name": "鸡蛋", "grams": 0}]},
    {"items": [{"name": "鸡蛋", "grams": -2}]},
    {"items": [{"name": "鸡蛋", "grams": "NaN"}]},
    {"items": [{"name": "鸡蛋", "grams": "Infinity"}]},
    {"items": [{"name": "鸡蛋", "grams": True}]},
    {"items": [{"name": "鸡蛋", "grams": 100001}]},
    {"items": [{"name": "鸡蛋", "amount": 101, "unit": "kg"}]},
    {"items": [{"name": "鸡蛋1000kg", "amount": 1000}]},
    {"items": [{"name": "鸡蛋"}]},
])
def test_confirm_request_is_validated(run_api, change):
    async def scenario(client, _):
        payload = {"name": "测试菜", "servings": 1, "items": [{"name": "鸡蛋", "grams": 100}]}
        payload.update(change)
        response = await client.post("/api/v1/analyze/text/confirm", json=payload)
        assert response.status_code == 422, response.text
    run_api(scenario, user="alice")


@pytest.mark.parametrize("source", ["model", "rule"])
def test_kitchen_renormalizes_preserves_mass_and_current_targets(run_api, monkeypatch, source):
    seen = []
    original_targets = kitchen.compute_targets

    def targets(current):
        seen.append(current.user_id)
        return original_targets(current)

    async def interpret(*_):
        return [{"text": "测试解读", "used_fields": [], "source": "model" if source == "model" else "template"}]

    async def extract(_):
        return {"name": "测试食谱", "servings": 1, "items": [{"name": "蛋", "grams": 100}], "source": source}

    async def match(db, items, tags, **kwargs):
        assert tags["dislikes"] == ["花生"]
        return {"items": [], "unresolved": [], "assumed": [], "total": 0, "matches": []}

    monkeypatch.setattr(kitchen, "compute_targets", targets)
    monkeypatch.setattr(kitchen.generate, "interpret_nutrition", interpret)
    monkeypatch.setattr(kitchen.generate, "extract_recipe_text", extract)
    monkeypatch.setattr(kitchen.matcher, "match_by_ingredients", match)

    async def scenario(client, factory):
        async with factory() as db:
            db.add_all([
                UserProfile(user_id="alice", dislikes='["花生"]'),
                UserProfile(user_id="local", age=16),
                Ingredient(id=1, name="鸡蛋", aliases='["蛋"]', kcal=100, protein=10, fat=5,
                           carbs=1, fiber=0, sodium=1),
                Recipe(id=1, name="蒸蛋", servings=1),
                RecipeIngredient(recipe_id=1, ingredient_id=1, amount=100, unit="g"),
            ])
            await db.commit()
        response = await client.post("/api/v1/analyze/text/confirm", json={
            "servings": 1,
            "items": [
                {"name": "蛋", "grams": 100, "amount": 2, "unit": "kg", "food_id": 999, "status": "unresolved"},
                {"name": "陌生食材", "grams": 100, "food_id": 1, "status": "resolved"},
                {"name": "鸡蛋", "grams": 100, "status": "ignored"},
                {"name": "鸡蛋", "grams": 100, "ignored": True},
            ],
        })
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["nutrition"]["kcal"] == 100
        assert result["nutrition"]["coverage"] == 0.25
        assert result["ai_generated"] is (source == "model") and result["notice"]
        by_count = await client.post("/api/v1/analyze/text/confirm", json={
            "servings": 1, "items": [{"raw": "鸡蛋", "amount": 2, "unit": "个"}],
        })
        assert by_count.status_code == 200, by_count.text
        assert by_count.json()["nutrition"]["kcal"] == 100
        extracted = await client.post("/api/v1/analyze/text", json={"text": "鸡蛋100克"})
        assert extracted.status_code == 200
        assert extracted.json()["ai_generated"] is (source == "model")
        assert extracted.json()["source"] == source
        assert extracted.json()["confirmed"] is False
        matched = await client.post("/api/v1/match/by-ingredients", json={"items": [{"name": "鸡蛋"}]})
        assert matched.status_code == 200
        interpreted = await client.post("/api/v1/recipes/1/interpret")
        assert interpreted.status_code == 200, interpreted.text
        assert interpreted.json()["ai_generated"] is (source == "model")
        assert seen == ["alice", "alice", "alice"]
    run_api(scenario, user="alice")
