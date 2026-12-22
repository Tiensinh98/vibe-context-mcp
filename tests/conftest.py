"""Fixtures. Database tests run on a real Postgres started in Docker."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from app.db.engine import build_session_factory
from app.db.uow import UnitOfWorkFactory, unit_of_work_factory
from app.models import Base
from app.schemas.projects import ProjectCreate
from app.services.memory import MemoryService
from app.services.projects import ProjectService

ROOT = Path(__file__).parent.parent
POSTGRES_IMAGE = "postgres:18"


def alembic_config(connection: Connection) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["connection"] = connection
    return config


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer(POSTGRES_IMAGE, driver="asyncpg") as container:
        url = container.get_connection_url()

        async def migrate() -> None:
            engine = create_async_engine(url)
            async with engine.begin() as connection:
                await connection.run_sync(
                    lambda sync: command.upgrade(alembic_config(sync), "head")
                )
            await engine.dispose()

        asyncio.run(migrate())
        yield url


@pytest.fixture
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url)
    yield engine

    async with engine.begin() as connection:
        tables = ", ".join(Base.metadata.tables)
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))

    await engine.dispose()


@pytest.fixture
def uow_factory(engine: AsyncEngine) -> UnitOfWorkFactory:
    return unit_of_work_factory(build_session_factory(engine))


@pytest.fixture
async def projects(uow_factory: UnitOfWorkFactory) -> ProjectService:
    """The project service, with project `mgl-be` registered."""
    service = ProjectService(uow_factory)
    await service.register(ProjectCreate(project_id="mgl-be", default_branch="dev"), author="minh")
    return service


@pytest.fixture
def memory(uow_factory: UnitOfWorkFactory, projects: ProjectService) -> MemoryService:
    return MemoryService(uow_factory)
