"""The indexing loop."""

import asyncio
import contextlib
import logging

from app.core.constants import INDEX_FAILURE_PAUSE_SECONDS
from app.core.errors import AppError
from app.services.indexing import IndexingService

logger = logging.getLogger(__name__)


async def run_indexer(
    service: IndexingService,
    stop: asyncio.Event,
    *,
    poll_seconds: float,
    failure_pause_seconds: float = INDEX_FAILURE_PAUSE_SECONDS,
) -> None:
    """Index changed documents until `stop` is set. The current document is finished first.

    Args:
        service: The indexing service.
        stop: Set it to end the loop.
        poll_seconds: Pause when the queue is empty.
        failure_pause_seconds: Pause when Postgres or Qdrant cannot be reached.
    """
    while not stop.is_set():
        try:
            pause = 0.0 if await service.run_next() else poll_seconds
        except AppError as error:
            logger.warning("Indexing is paused: %s", error.message)
            pause = failure_pause_seconds
        except Exception:
            # An outage must not end the loop. The queue is safe in Postgres.
            logger.exception("The index queue cannot be processed, trying again later")
            pause = failure_pause_seconds

        if pause:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=pause)
