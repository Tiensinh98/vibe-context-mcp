"""Fixtures. Database tests run on a real Postgres started in Docker."""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from qdrant_client import AsyncQdrantClient
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.qdrant import QdrantContainer
from testcontainers.core.container import Reaper

from app.db.engine import build_session_factory
from app.db.uow import UnitOfWorkFactory, unit_of_work_factory
from app.integrations.qdrant_index import QdrantSearchIndex
from app.models import Base
from app.schemas.projects import ProjectCreate
from app.services.indexing import IndexingService
from app.services.memory import MemoryService
from app.services.projects import ProjectService
from app.services.search import SearchService
from tests.fakes import DIMENSION, FakeEmbedder

ROOT = Path(__file__).parent.parent
POSTGRES_IMAGE = "postgres:18"
QDRANT_IMAGE = "qdrant/qdrant:v1.20.4"


def alembic_config(connection: Connection) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["connection"] = connection
    return config


@pytest.fixture(scope="session")
def container_cleanup() -> None:
    """Start the testcontainers cleanup container, which sometimes reports its port too late."""
    for _ in range(4):
        try:
            Reaper.get_instance()
        except ConnectionError:
            time.sleep(1)
        else:
            return

    Reaper.get_instance()


@pytest.fixture(scope="session")
def database_url(container_cleanup: None) -> Iterator[str]:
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


@pytest.fixture(scope="session")
def qdrant_url(container_cleanup: None) -> Iterator[str]:
    with QdrantContainer(QDRANT_IMAGE) as container:
        yield f"http://{container.rest_host_address}"


@pytest.fixture
async def index(qdrant_url: str) -> AsyncIterator[QdrantSearchIndex]:
    """An empty index in its own collection."""
    client = AsyncQdrantClient(url=qdrant_url)
    index = QdrantSearchIndex(
        client, collection_prefix=uuid.uuid4().hex, model_name="fake", dimension=DIMENSION
    )
    await index.ensure_ready()
    yield index
    await client.delete_collection(index.collection)
    await client.close()


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def indexing(
    uow_factory: UnitOfWorkFactory, embedder: FakeEmbedder, index: QdrantSearchIndex
) -> IndexingService:
    return IndexingService(uow_factory, embedder, index)


@pytest.fixture
def search(
    uow_factory: UnitOfWorkFactory, embedder: FakeEmbedder, index: QdrantSearchIndex
) -> SearchService:
    return SearchService(uow_factory, embedder, index)
