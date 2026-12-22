"""Health checks for the hosting platform. They need no API key and reveal nothing."""

import asyncio
import logging
from http import HTTPStatus

from fastapi import APIRouter, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.container import Container

_READY_TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> dict[str, str]:
    """The process answers requests."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request, response: Response) -> dict[str, str]:
    """Postgres is reachable. Qdrant is not checked: reads and writes work without it."""
    container: Container = request.app.state.container

    try:
        async with (
            asyncio.timeout(_READY_TIMEOUT_SECONDS),
            container.engine.connect() as connection,
        ):
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as error:
        # `TimeoutError` is an `OSError`.
        logger.warning("Postgres is not reachable: %s", type(error).__name__)
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
        return {"status": "database unavailable"}

    return {"status": "ok"}
