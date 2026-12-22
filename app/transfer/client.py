"""HTTP client for the document routes of the server."""

from http import HTTPStatus
from types import TracebackType
from typing import Self
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, TypeAdapter

from app.core.errors import AppError, InvalidInputError
from app.models.enums import DocType
from app.schemas.memory import DocumentRead, DocumentWrite, MemoryTarget, WriteResult

_TIMEOUT_SECONDS = 60
_LOCAL_HOSTS = ("localhost", "127.0.0.1")
_DOCUMENTS = TypeAdapter(list[DocumentRead])


class ServerError(AppError):
    """The server refused a request or cannot be reached."""

    code = "server_error"


class MemoryClient:
    """Reads and writes whole documents. Use it with `async with`."""

    def __init__(self, server: str, key: SecretStr) -> None:
        """Create the client.

        Raises:
            InvalidInputError: If the API key would travel unencrypted.
        """
        url = urlsplit(server)

        if url.scheme != "https" and url.hostname not in _LOCAL_HOSTS:
            raise InvalidInputError("Use https, or the API key can be read on the network.")

        self._http = httpx.AsyncClient(
            base_url=server,
            headers={"X-API-Key": key.get_secret_value()},
            timeout=_TIMEOUT_SECONDS,
        )

    async def __aenter__(self) -> Self:
        """Open the connection pool."""
        await self._http.__aenter__()

        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close all connections."""
        await self._http.__aexit__(exc_type, exc, traceback)

    async def read_documents(self, target: MemoryTarget) -> dict[DocType, DocumentRead]:
        """Return every document as the branch sees it."""
        response = await self._send("GET", "/api/v1/documents", params=target.model_dump())

        return {item.doc_type: item for item in _DOCUMENTS.validate_json(response.content)}

    async def replace_document(self, doc_type: DocType, payload: DocumentWrite) -> WriteResult:
        """Store a whole document."""
        response = await self._send(
            "PUT", f"/api/v1/documents/{doc_type}", json=payload.model_dump(mode="json")
        )

        return WriteResult.model_validate_json(response.content)

    async def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, object] | None = None,
    ) -> httpx.Response:
        try:
            response = await self._http.request(method, path, params=params, json=json)
        except httpx.HTTPError as error:
            raise ServerError(f"The server cannot be reached: {type(error).__name__}.") from error

        if response.status_code != HTTPStatus.OK:
            raise ServerError(f"HTTP {response.status_code}: {response.text[:500]}")

        return response
