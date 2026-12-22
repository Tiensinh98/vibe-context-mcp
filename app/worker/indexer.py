"""The indexing loop."""

import asyncio
import contextlib
import logging

from app.services.indexing import IndexingService

logger = logging.getLogger(__name__)


async def run_indexer(
    service: IndexingService, stop: asyncio.Event, *, poll_seconds: float
) -> None:
    """Index changed documents until `stop` is set. The current document is finished first.

    Args:
        service: The indexing service.
        stop: Set it to end the loop.
        poll_seconds: Pause when the queue is empty or cannot be read.
    """
    while not stop.is_set():
        try:
            found_job = await service.run_next()
        except Exception:
            # The database may be unavailable for a while. The queue is safe there.
            logger.exception("Reading the index queue failed")
            found_job = False

        if not found_job:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
