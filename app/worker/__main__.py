"""Entry point of a separate worker: `python -m app.worker`.

The server runs the same loop by default (`INDEX_IN_SERVER`), so this is needed only to move
indexing out of the server. Running both at the same time is safe.
"""

import asyncio
import signal

from app.container import build_container
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.worker.indexer import run_indexer


async def run(settings: Settings, stop: asyncio.Event) -> None:
    """Run the indexer until `stop` is set, then clean up."""
    container = build_container(settings)

    try:
        await container.embedder.load()
        await run_indexer(container.indexing, stop, poll_seconds=settings.INDEX_POLL_SECONDS)
    finally:
        await container.aclose()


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
