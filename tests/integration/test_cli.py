import asyncio
from collections.abc import Iterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.cli.__main__ import main
from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.db.uow import UnitOfWorkFactory
from app.services.api_keys import ApiKeyService
from app.services.projects import ProjectService


@pytest.fixture(autouse=True)
def settings(
    database_url: str, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def run(*arguments: str) -> int:
    return await asyncio.to_thread(main, arguments)


async def test_key_lifecycle(
    projects: ProjectService, uow_factory: UnitOfWorkFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    service = ApiKeyService(uow_factory)

    assert await run("project", "add", "web", "--default-branch", "main") == 0
    assert await run("project", "list") == 0
    assert capsys.readouterr().out.splitlines()[1:] == ["mgl-be", "web"]

    assert await run("key", "create", "--owner", "lan", "--projects", "mgl-be:rw,web:r") == 0
    old = capsys.readouterr().out.splitlines()[-1]
    caller = await service.authenticate(old)
    assert (caller.owner, caller.projects) == ("lan", {"mgl-be": True, "web": False})

    assert await run("key", "rotate", old[:16], "--expires-days", "30") == 0
    new = capsys.readouterr().out.splitlines()[1]
    assert (await service.authenticate(new)).projects == caller.projects
    await service.authenticate(old)

    assert await run("key", "revoke", old[:16]) == 0
    with pytest.raises(AuthenticationError, match="revoked"):
        await service.authenticate(old)
    assert await run("key", "rotate", old[:16]) == 1

    capsys.readouterr()
    assert await run("key", "list") == 0
    listing = capsys.readouterr().out
    assert "REVOKED" in listing
    assert "mgl-be:rw,web:r" in listing
    assert old not in listing
    assert new not in listing


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["key", "create", "--owner", "lan", "--projects", "nope:r"], "not registered"),
        (["key", "create", "--owner", " ", "--projects", "mgl-be:r"], "owner"),
        (
            ["key", "create", "--owner", "x", "--projects", "mgl-be:r", "--expires-days", "9999"],
            "expires_days",
        ),
        (["key", "revoke", "vck_missing"], "No API key"),
    ],
)
async def test_mistakes_are_explained(
    projects: ProjectService,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    message: str,
) -> None:
    assert await run(*arguments) == 1
    assert message in capsys.readouterr().err


def test_access_must_be_stated() -> None:
    with pytest.raises(SystemExit):
        main(["key", "create", "--owner", "lan", "--projects", "mgl-be"])


async def test_reindex_queues_documents(capsys: pytest.CaptureFixture[str]) -> None:
    assert await run("reindex") == 0
    assert "queued" in capsys.readouterr().out
