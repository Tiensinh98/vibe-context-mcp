"""Alembic environment. Uses a shared connection when one is passed, else `DATABASE_URL`."""

import asyncio

from alembic import context
from sqlalchemy import Connection

from app.core.config import get_settings
from app.db.engine import build_engine
from app.models import Base


def run_migrations(connection: Connection) -> None:
    """Run the migrations on an open connection."""
    context.configure(
        connection=connection, target_metadata=Base.metadata, compare_server_default=True
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_with_settings() -> None:
    """Connect with the application settings and migrate."""
    engine = build_engine(get_settings())

    async with engine.connect() as connection:
        await connection.run_sync(run_migrations)

    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported.")

shared_connection = context.config.attributes.get("connection")

if shared_connection is None:
    asyncio.run(run_with_settings())
else:
    run_migrations(shared_connection)
