"""The application: `uvicorn --factory app.api.main:create_app`."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.auth import ApiKeyMiddleware
from app.api.documents import router as documents_router
from app.api.errors import register_error_handlers
from app.api.health import router as health_router
from app.api.mcp_server import MCP_PATH, build_mcp_app, build_mcp_server
from app.container import Container, build_container
from app.core.config import Settings, get_settings
from app.core.constants import INDEX_SHUTDOWN_SECONDS
from app.core.logging import configure_logging
from app.worker.indexer import run_indexer

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, *, container: Container | None = None) -> FastAPI:
    """Build the app without any I/O. The lifespan loads the model and starts the indexer.

    Args:
        settings: Read from the environment when omitted. Ignored when `container` is given.
        container: A prebuilt container, for tests.
    """
    # Before the MCP SDK, which would otherwise install its own log format.
    configure_logging()
    container = container or build_container(settings or get_settings())
    server = build_mcp_server(container)
    mcp_app = build_mcp_app(server, container.settings.allowed_hosts)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            await container.embedder.load()
            # A mounted app's own lifespan never runs, so its session manager is started here.
            async with server.session_manager.run(), _background_indexer(container):
                yield
        finally:
            await container.aclose()

    app = FastAPI(
        title="vibe-context", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.container = container
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(documents_router)
    app.mount("/", ApiKeyMiddleware(mcp_app, container.api_keys, MCP_PATH))

    return app


@asynccontextmanager
async def _background_indexer(container: Container) -> AsyncIterator[None]:
    """Run the indexing loop next to the server, unless a separate worker does it."""
    if not container.settings.INDEX_IN_SERVER:
        yield
        return

    stop = asyncio.Event()
    task = asyncio.create_task(
        run_indexer(container.indexing, stop, poll_seconds=container.settings.INDEX_POLL_SECONDS)
    )

    try:
        yield
    finally:
        stop.set()

        # A document that is not finished in time is indexed again when its lease ends.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(task, timeout=INDEX_SHUTDOWN_SECONDS)
