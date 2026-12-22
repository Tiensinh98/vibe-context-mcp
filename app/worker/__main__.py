"""Entry point: `python -m app.worker`."""

import asyncio
import signal

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.engine import build_engine, build_session_factory
from app.db.uow import unit_of_work_factory
from app.integrations.fastembed_embedder import FastEmbedEmbedder
from app.integrations.qdrant_index import QdrantSearchIndex, build_qdrant_client
from app.services.indexing import IndexingService
from app.worker.indexer import run_indexer


async def run(settings: Settings, stop: asyncio.Event) -> None:
    """Connect everything, run the indexer until `stop` is set, then clean up."""
    embedder = await FastEmbedEmbedder.load(settings)
    engine = build_engine(settings)
    client = build_qdrant_client(settings)

    try:
        index = QdrantSearchIndex(
            client,
            collection_prefix=settings.QDRANT_COLLECTION,
            model_name=embedder.model_name,
            dimension=embedder.dimension,
        )
        await index.ensure_ready()
        service = IndexingService(
            unit_of_work_factory(build_session_factory(engine)), embedder, index
        )
        await run_indexer(service, stop, poll_seconds=settings.INDEX_POLL_SECONDS)
    finally:
        await client.close()
        await engine.dispose()


async def main() -> None:
    """Run until the process is asked to stop."""
    configure_logging()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    for name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(name, stop.set)

    await run(get_settings(), stop)


if __name__ == "__main__":
    asyncio.run(main())
