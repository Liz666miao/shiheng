"""Async PostgreSQL migrations; SQLite is only an explicit legacy/test backend."""
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# ConfigParser requires %% to preserve URL-encoded passwords.
try:
    database_url = make_url(settings.database_url)
except (ArgumentError, ValueError, TypeError):
    raise RuntimeError("Invalid DATABASE_URL; configure a PostgreSQL + asyncpg URI.") from None
if database_url.drivername != "postgresql+asyncpg":
    raise RuntimeError(
        "Alembic migrations require a PostgreSQL + asyncpg DATABASE_URL; "
        "SQLite is supported only for explicit offline tests or legacy previews."
    )
config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))

# Load application metadata only after validating the migration target.
from app.db.database import Base  # noqa: E402
from app.db import models  # noqa: E402, F401 -- register ORM metadata

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL without connecting; never log the database URI."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        echo=False,
        hide_parameters=True,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
