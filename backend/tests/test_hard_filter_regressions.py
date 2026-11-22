"""厨具硬过滤回归：独立内存 SQLite，不读取配置文件或连接业务库。"""
import asyncio
import json
import os
import sqlite3
from unittest.mock import patch

import pytest
from pydantic_settings.sources import DotEnvSettingsSource
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# 单独运行本文件时，ORM 导入也不能读取 .env 或创建业务库连接。
with (
    patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}),
    patch.dict(os.environ, {"DATABASE_URL": "sqlite+aiosqlite:///:memory:", "DEBUG": "false"}),
):
    from app.db.database import Base
    from app.db.models import Recipe
    from app.services.hard_filter import fetch_candidates, second_check


@pytest.fixture(autouse=True)
def memory_only(monkeypatch):
    original_connect = sqlite3.connect

    def connect(database, *args, **kwargs):
        if str(database) != ":memory:":
            pytest.fail("厨具回归测试禁止连接文件数据库")
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    monkeypatch.setattr(sqlite3.dbapi2, "connect", connect)
    monkeypatch.setattr(DotEnvSettingsSource, "_read_env_files", lambda self: {})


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


@pytest.mark.parametrize("available,expected_ids", [
    (None, set(range(1, 9))),
    ([], set(range(1, 9))),
    (["", " "], set(range(1, 9))),
    (["蒸锅"], {1, 5, 6, 7}),
    (["炒锅"], {2, 5, 6, 7}),
    (["烤箱"], {5, 6, 7, 8}),
    (["蒸锅", "炒锅"], {1, 2, 3, 5, 6, 7}),
    (["蒸锅", "烤箱"], {1, 5, 6, 7, 8}),
    (["炒锅", "烤箱"], {2, 5, 6, 7, 8}),
    (["烤箱", "炒锅", "蒸锅"], set(range(1, 9))),
    ([" 蒸锅 ", "炒锅", "蒸锅", ""], {1, 2, 3, 5, 6, 7}),
    (["锅"], {5, 6, 7}),
    (["%"], {5, 6, 7}),
])
def test_fetch_and_second_check_require_complete_cookware(available, expected_ids):
    async def scenario(db):
        db.add_all([
            Recipe(id=1, name="仅蒸", cookware=json.dumps(["蒸锅"], ensure_ascii=False)),
            Recipe(id=2, name="仅炒", cookware=json.dumps(["炒锅"], ensure_ascii=False)),
            Recipe(id=3, name="先炒后蒸", cookware=json.dumps(["炒锅", "蒸锅"], ensure_ascii=False)),
            # 转义与非转义 JSON 表示同一需求，不能用文本 LIKE 判定。
            Recipe(id=4, name="炒蒸烤组合", cookware=json.dumps(["炒锅", "蒸锅", "烤箱"])),
            Recipe(id=5, name="空数组", cookware="[]"),
            Recipe(id=6, name="空字符串", cookware=""),
            Recipe(id=7, name="未声明"),
            Recipe(id=8, name="仅烤", cookware=json.dumps(["烤箱"], ensure_ascii=False)),
        ])
        await db.commit()
        db.expunge_all()
        all_recipes = await fetch_candidates(db)
        assert [recipe.id for recipe in all_recipes] == list(range(1, 9))
        filtered = await fetch_candidates(db, cookware=available)
        assert [recipe.id for recipe in filtered] == sorted(expected_ids)
        for recipe in all_recipes:
            problems = second_check(recipe, {"cookware": available})
            if recipe.id in expected_ids:
                assert problems == []
            else:
                assert len(problems) == 1 and "缺少所需厨具" in problems[0]
                missing = set(json.loads(recipe.cookware)) - set(available)
                assert all(name in problems[0] for name in missing)

    run_in_memory(scenario)


@pytest.mark.parametrize("raw", [None, "", "[]"])
def test_second_check_undeclared_cookware_has_no_extra_requirement(raw):
    recipe = Recipe(name="未声明厨具", cookware=raw, ingredients=[])
    assert second_check(recipe, {"cookware": ["蒸锅"]}) == []
    assert second_check(recipe, {}) == []
