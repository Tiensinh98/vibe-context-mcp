import asyncio
import subprocess
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.models.enums import DocType
from app.schemas.memory import MemoryTarget
from app.services.memory import MemoryService
from app.transfer.__main__ import KEY_VARIABLE, main
from app.transfer.files import FILE_BY_DOC_TYPE, MEMORY_FOLDER
from tests.integration.helpers import CONTEXT, LESSONS, PATTERNS, at, on, text
from tests.integration.test_server import Server, server

__all__ = ["server"]

TECH = DocType.TECH_CONTEXT


class Clone:
    """A git repository with memory files."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir()
        self.git("init", "-q", "-b", "dev")

    def git(self, *arguments: str) -> str:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        command = ["git", *identity, "-C", str(self.path), *arguments]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    def commit(self, **documents: str) -> None:
        for name, content in documents.items():
            file = self.path / MEMORY_FOLDER / FILE_BY_DOC_TYPE[DocType(name)]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "x")


@pytest.fixture
def clone(tmp_path: Path) -> Clone:
    """`@feat/x` changed three documents; `dev` moved on afterwards; `old` is merged."""
    clone = Clone(tmp_path / "clone")
    clone.commit(
        activeContext="## Focus\n\ndev",
        techContext="## A\n\n1\n\n## B\n\n1",
        lessons="## L1\n\none",
    )
    clone.git("branch", "old")
    clone.git("checkout", "-q", "-b", "@feat/x")
    clone.commit(
        activeContext="## Focus\n\nx", techContext="## A\n\nx\n\n## B\n\n1", lessons="## L1\n\nx"
    )
    clone.git("checkout", "-q", "dev")
    clone.commit(techContext="## A\n\n1\n\n## B\n\nnewer")
    return clone


@pytest.fixture
async def key(server: Server, monkeypatch: pytest.MonkeyPatch) -> str:
    key = await server.key(mgl_be=True)
    monkeypatch.setenv(KEY_VARIABLE, key)
    return key


async def run(command: str, *arguments: str, code: int = 0) -> None:
    result = await asyncio.to_thread(main, [command, "--project", "mgl-be", *arguments])
    assert result == code


def importing(clone: Clone, *arguments: str) -> tuple[str, ...]:
    return ("import", "--repo", str(clone.path), "--default-branch", "dev", *arguments)


async def test_import_writes_only_what_the_branch_changed(
    clone: Clone,
    server: Server,
    key: str,
    memory: MemoryService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    command = importing(clone, "--branch", "@feat/x", "--branch", "old", "--server", server.url)
    before = clone.git("status", "--short", "--branch") + clone.git("for-each-ref")

    await run(*command)
    assert "would be written" in capsys.readouterr().out
    assert await text(memory, "dev", CONTEXT) == ""

    await run(*command, "--write")
    report = capsys.readouterr().out
    assert (await text(memory, "@feat/x", CONTEXT)).strip() == "## Focus\n\nx"
    assert (await text(memory, "@feat/x", TECH)).strip() == "## A\n\nx\n\n## B\n\nnewer"
    assert (await text(memory, "@feat/x", LESSONS)).strip() == "## L1\n\none"
    assert "@feat/x: lessons > L1 (edited on the branch)" in report
    assert "Nothing of its own" in report
    stored = await memory.read_document(at("@feat/x"), CONTEXT)
    assert stored.sections[0].author == "minh"
    assert stored.commit == clone.git("rev-parse", "@feat/x").strip()

    await run(*command, "--write")
    assert " - written" not in capsys.readouterr().out
    assert clone.git("status", "--short", "--branch") + clone.git("for-each-ref") == before


async def test_team_edits_on_the_server_are_kept(
    clone: Clone,
    server: Server,
    key: str,
    memory: MemoryService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nteam", author="lan")
    command = importing(clone, "--server", server.url, "--write")

    await run(*command)
    assert "kept: the server has another version" in capsys.readouterr().out
    assert (await text(memory, "dev", CONTEXT)).strip() == "## Focus\n\nteam"

    await run(*command, "--overwrite")
    assert (await text(memory, "dev", CONTEXT)).strip() == "## Focus\n\ndev"
    assert len(await memory.list_revisions(at("dev"), CONTEXT)) == 2


async def test_export_can_be_imported_without_loss(
    server: Server, key: str, memory: MemoryService, tmp_path: Path
) -> None:
    await memory.replace_document(
        on("dev"), PATTERNS, "intro\n\n## A\n\n- ü\n\n```\n## no\n```\n\n## A\n\n2", author="minh"
    )
    await memory.update_section(on("x"), PATTERNS, "A", "x", author="minh")
    await memory.replace_document(on("dev"), LESSONS, "## L1\n\none", author="minh")
    clone = Clone(tmp_path / "copy")
    folder = clone.path / MEMORY_FOLDER

    export = ("export", "--server", server.url, "--branch", "x", "--folder", str(folder))
    await run(*export)
    await run(*export, code=1)
    clone.commit()
    await run(
        *("import", "--repo", str(clone.path), "--default-branch", "dev"),
        *("--server", server.url, "--write", "--overwrite"),
    )

    assert await text(memory, "dev", PATTERNS) == await text(memory, "x", PATTERNS)
    assert (await text(memory, "dev", LESSONS)).strip() == "## L1\n\none"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--write"], "--write needs --server"),
        (["--branch", "missing"], "was not found"),
        (["--server", "http://example.com"], "Use https"),
        (["--server", "http://127.0.0.1:1"], "cannot be reached"),
        (["--branch=--help"], "was not found"),
    ],
)
async def test_import_problems_are_explained(
    clone: Clone,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    message: str,
) -> None:
    monkeypatch.setenv(KEY_VARIABLE, "vck_x")
    await run(*importing(clone, *arguments), code=1)
    assert message in capsys.readouterr().err


async def test_document_routes_check_access(server: Server, memory: MemoryService) -> None:
    reader = {"X-API-Key": await server.key(mgl_be=False)}
    query = MemoryTarget(project_id="mgl-be", branch="dev").model_dump()
    payload: dict[str, Any] = {**query, "expected_revision": 0, "content": "## A\n\n1"}
    writer = {"X-API-Key": await server.key(mgl_be=True)}

    async with httpx2.AsyncClient(base_url=server.url) as http:

        async def status(method: str, path: str = "", **options: Any) -> int:
            response = await http.request(method, f"/api/v1/documents{path}", **options)
            return response.status_code

        assert await status("GET", params=query) == 401
        assert await status("PUT", "/lessons", json=payload) == 401
        assert await status("GET", params=query, headers=reader) == 200
        assert await status("PUT", "/lessons", json=payload, headers=reader) == 403
        other = {**query, "project_id": "other"}
        assert await status("GET", params=other, headers=writer) == 403
        assert await status("PUT", "/lessons", json=payload | other, headers=writer) == 403
        assert await status("PUT", "/lessons", json=payload, headers=writer) == 200
        assert await status("PUT", "/lessons", json=payload, headers=writer) == 409
