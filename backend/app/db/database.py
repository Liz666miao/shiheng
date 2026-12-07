"""SQLAlchemy 异步连接：PostgreSQL + asyncpg，显式 SQLite 仅供离线兼容。"""
from collections.abc import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# echo=True 可打印 SQL 调试
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    future=True,
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：获取数据库会话"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """PostgreSQL 只校验迁移；显式 SQLite 保留离线测试/旧预览初始化。"""
    async with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            await _check_postgresql_schema(conn)
        elif conn.dialect.name == "sqlite":
            await conn.run_sync(Base.metadata.create_all)
            await _ensure_columns(conn)
        else:
            raise RuntimeError("仅支持 PostgreSQL 或显式配置的 SQLite")


_REQUIRED_REVISION = "0002_recipe_vectors"


async def _check_postgresql_schema(conn: AsyncConnection) -> None:
    """只读检查，不在应用启动时建表、迁移或安装扩展。"""
    version_table = (
        await conn.execute(text("SELECT to_regclass('alembic_version')"))
    ).scalar_one()
    revisions = set()
    if version_table is not None:
        revisions = set(
            (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars()
        )
    has_vector = (
        await conn.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
    ).scalar_one()
    if revisions != {_REQUIRED_REVISION} or not has_vector:
        raise RuntimeError(
            "PostgreSQL 知识库未就绪：需要 Alembic 版本 0002_recipe_vectors "
            "及 vector 扩展。请确认 DATABASE_URL 指向目标 PostgreSQL 数据库，"
            "在 backend 目录执行 alembic upgrade head；首次迁移账号须有安装 vector 扩展权限。"
            "应用不会自动建表或安装扩展。"
        )


# 仅显式 SQLite 的轻量补列；PostgreSQL 必须通过 Alembic 迁移。
_EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "recipes": {
        "cookware": "VARCHAR(200) DEFAULT '[]'",
        "knowledge_version": "INTEGER NOT NULL DEFAULT 1",
    },
    "ingredients": {
        "vitamin_a": "FLOAT",
        "vitamin_b1": "FLOAT",
        "vitamin_b2": "FLOAT",
        "vitamin_c": "FLOAT",
        "vitamin_e": "FLOAT",
        "calcium": "FLOAT",
        "iron": "FLOAT",
        "zinc": "FLOAT",
        "selenium": "FLOAT",
        "potassium": "FLOAT",
    },
    "user_profiles": {
        "cuisine": "VARCHAR(20) DEFAULT ''",
        "target_mode": "VARCHAR(20) DEFAULT 'auto'",
        "target_confirmed": "BOOLEAN DEFAULT 0",
    },
    "call_logs": {
        "input_text": "TEXT DEFAULT ''",
        "output_text": "TEXT DEFAULT ''",
        "detail": "TEXT DEFAULT '{}'",
    },
}


async def _ensure_columns(conn) -> None:
    for table, columns in _EXTRA_COLUMNS.items():
        rows = (await conn.exec_driver_sql(f"PRAGMA table_info({table})")).fetchall()
        existing = {row[1] for row in rows}
        for name, ddl in columns.items():
            if name not in existing:
                await conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
