import asyncio
from unittest.mock import AsyncMock

from app.services.indexing import IndexingService
from app.worker.indexer import run_indexer


async def test_loop_survives_errors_and_stops() -> None:
    stop = asyncio.Event()
    service = AsyncMock(spec=IndexingService)
    outcomes: list[bool | Exception] = [True, OSError("database is down"), False, True]

    async def run_next() -> bool:
        outcome = outcomes.pop(0)

        if not outcomes:
            stop.set()

        if isinstance(outcome, Exception):
            raise outcome

        return outcome

    service.run_next.side_effect = run_next

    async with asyncio.timeout(2):
        await run_indexer(service, stop, poll_seconds=0.01, failure_pause_seconds=0.01)

    assert outcomes == []
