"""Dependencies of the REST routes."""

from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader

from app.api.auth import API_KEY_HEADER
from app.container import Container
from app.schemas.api_keys import Principal

_api_key_header = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)


def get_container(request: Request) -> Container:
    """Return the container of this process."""
    container: Container = request.app.state.container

    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_caller(
    container: ContainerDep, key: Annotated[str | None, Security(_api_key_header)]
) -> Principal:
    """Return the caller the API key belongs to."""
    return await container.api_keys.authenticate((key or "").strip())


PrincipalDep = Annotated[Principal, Depends(get_caller)]
