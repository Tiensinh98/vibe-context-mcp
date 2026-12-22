"""Composition root: every stateful resource of a process, built once from the settings."""

from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.db.engine import build_engine, build_session_factory
from app.db.uow import unit_of_work_factory
from app.integrations.fastembed_embedder import FastEmbedEmbedder
from app.integrations.qdrant_index import QdrantSearchIndex, build_qdrant_client
from app.services.api_keys import ApiKeyService
from app.services.indexing import IndexingService
from app.services.memory import MemoryService
from app.services.ports import TextEmbedder
from app.services.projects import ProjectService
from app.services.search import SearchService


@dataclass(frozen=True, slots=True)
class Container:
    """The services of this process and the connections behind them."""

    settings: Settings
    engine: AsyncEngine
    qdrant: AsyncQdrantClient
    embedder: TextEmbedder
    api_keys: ApiKeyService
    projects: ProjectService
    memory: MemoryService
    indexing: IndexingService
    search: SearchService

    async def aclose(self) -> None:
        """Release all connections."""
        await self.qdrant.close()
        await self.engine.dispose()


def build_container(settings: Settings, *, embedder: TextEmbedder | None = None) -> Container:
    """Wire everything without any I/O. Connections open on first use.

    Args:
        settings: The application settings.
        embedder: Replaces the real model in tests. Call its `load` before searching or indexing.
    """
    embedder = embedder or FastEmbedEmbedder(settings)
    engine = build_engine(settings)
    qdrant = build_qdrant_client(settings)
    uow_factory = unit_of_work_factory(build_session_factory(engine))
    index = QdrantSearchIndex(
        qdrant,
        collection_prefix=settings.QDRANT_COLLECTION,
        model_name=embedder.model_name,
        dimension=embedder.dimension,
    )

    return Container(
        settings=settings,
        engine=engine,
        qdrant=qdrant,
        embedder=embedder,
        api_keys=ApiKeyService(uow_factory),
        projects=ProjectService(uow_factory),
        memory=MemoryService(uow_factory),
        indexing=IndexingService(uow_factory, embedder, index),
        search=SearchService(uow_factory, embedder, index),
    )
