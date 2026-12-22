"""API key check in front of the MCP endpoint, and access to the caller inside tools."""

import logging
from http import HTTPStatus

from mcp.server.mcpserver import Context
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import AuthenticationError
from app.schemas.api_keys import Principal
from app.services.api_keys import ApiKeyService

API_KEY_HEADER = "X-API-Key"

logger = logging.getLogger(__name__)


class ApiKeyMiddleware:
    """Rejects requests without a valid key and stores the caller in the request state.

    Pure ASGI, because MCP responses are streamed. Only `path` is protected: other paths answer
    404, which tells MCP clients that this server has no OAuth login.
    """

    def __init__(self, app: ASGIApp, api_keys: ApiKeyService, path: str) -> None:
        """Wrap `app`.

        Args:
            app: The MCP application.
            api_keys: Checks the keys.
            path: The MCP endpoint.
        """
        self._app = app
        self._api_keys = api_keys
        self._path = path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one request."""
        if scope["type"] == "http" and scope["path"].rstrip("/") == self._path:
            try:
                principal = await self._api_keys.authenticate(
                    Headers(scope=scope).get(API_KEY_HEADER, "").strip()
                )
            except AuthenticationError as error:
                logger.warning("Rejected a request: %s", error.message)
                response = JSONResponse(
                    {"error": error.code, "message": error.message},
                    status_code=HTTPStatus.UNAUTHORIZED,
                )
                await response(scope, receive, send)
                return

            scope.setdefault("state", {})["principal"] = principal

        await self._app(scope, receive, send)


def get_principal(context: Context) -> Principal:
    """Return the caller that `ApiKeyMiddleware` verified for this request."""
    request = context.request_context.request

    if not isinstance(request, Request) or not isinstance(
        principal := getattr(request.state, "principal", None), Principal
    ):
        raise RuntimeError("Tool called without the API key middleware")

    return principal
