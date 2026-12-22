"""Map application errors to HTTP responses for the REST routes."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import (
    AppError,
    AuthenticationError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    SearchUnavailableError,
)

_STATUS_BY_TYPE: tuple[tuple[type[AppError], HTTPStatus], ...] = (
    (InvalidInputError, HTTPStatus.BAD_REQUEST),
    (AuthenticationError, HTTPStatus.UNAUTHORIZED),
    (PermissionDeniedError, HTTPStatus.FORBIDDEN),
    (NotFoundError, HTTPStatus.NOT_FOUND),
    (ConflictError, HTTPStatus.CONFLICT),
    (SearchUnavailableError, HTTPStatus.SERVICE_UNAVAILABLE),
)

logger = logging.getLogger(__name__)


async def _handle_app_error(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, AppError):
        raise error

    status = next(
        (status for kind, status in _STATUS_BY_TYPE if isinstance(error, kind)),
        HTTPStatus.INTERNAL_SERVER_ERROR,
    )
    logger.info("%s %s: %d %s", request.method, request.url.path, status, error.code)

    return JSONResponse({"error": error.code, "message": error.message}, status_code=status)


def register_error_handlers(app: FastAPI) -> None:
    """Install the mapping on `app`."""
    app.add_exception_handler(AppError, _handle_app_error)
