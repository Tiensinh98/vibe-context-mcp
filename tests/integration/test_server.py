"""The whole path: HTTP, API keys, MCP tools, Postgres, the background indexer and Qdrant."""

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
import uvicorn
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api.main import create_app
from app.container import build_container
from app.core.config import Settings
from app.core.constants import CONTEXT_MAX_CHARS, PAGE_MAX_CHARS
from app.db.uow import UnitOfWorkFactory
from app.models import ApiKey
from app.schemas.api_keys import ApiKeyCreate
from app.schemas.projects import ProjectCreate
from app.services.api_keys import ApiKeyService
from app.services.projects import ProjectService
from tests.fakes import FakeEmbedder

SHA_1 = "a" * 40
SHA_2 = "b" * 40


@dataclass
class Server:
    url: str
    keys: ApiKeyService

    async def key(self, owner: str = "minh", **access: bool) -> str:
        projects = {name.replace("_", "-"): write for name, write in access.items()}
        issued = await self.keys.create(ApiKeyCreate(owner=owner, projects=projects))
        return issued.key.get_secret_value()

    @asynccontextmanager
    async def client(self, key: str) -> AsyncIterator[Client]:
        async with httpx2.AsyncClient(headers={"X-API-Key": key}, timeout=30) as http:
            transport = streamable_http_client(f"{self.url}/mcp", http_client=http)
            async with Client(transport) as client:
                yield client


@dataclass
class Caller:
    """Connects for every call, because fixtures cannot hold an MCP client open."""

    server: Server
    key: str

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        async with self.server.client(self.key) as client:
            return await client.call_tool(name, arguments)


@asynccontextmanager
async def serve(database_url: str, qdrant_url: str) -> AsyncIterator[str]:
    settings = Settings(
        DATABASE_URL=SecretStr(database_url),
        QDRANT_URL=qdrant_url,
        QDRANT_COLLECTION=uuid.uuid4().hex,
        INDEX_POLL_SECONDS=0.05,
    )
    container = build_container(settings, embedder=FakeEmbedder())
    app = create_app(container=container)
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())

    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)

    try:
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


@pytest.fixture
async def server(
    database_url: str,
    qdrant_url: str,
    engine: AsyncEngine,
    projects: ProjectService,
    uow_factory: UnitOfWorkFactory,
) -> AsyncIterator[Server]:
    await projects.register(ProjectCreate(project_id="other", default_branch="main"), author="x")
    async with serve(database_url, qdrant_url) as url:
        yield Server(url, ApiKeyService(uow_factory))


@pytest.fixture
async def client(server: Server) -> Caller:
    return Caller(server, await server.key(mgl_be=True))


async def call(
    client: Client | Caller,
    tool: str,
    *,
    error: bool = False,
    project_id: str = "mgl-be",
    **arguments: Any,
) -> str:
    result = await client.call_tool(tool, {"project_id": project_id, **arguments})
    content = result.content[0]
    assert isinstance(content, TextContent)
    assert bool(result.is_error) is error, content.text
    return content.text.removeprefix(f"Error executing tool {tool}: ")


async def write(
    client: Client | Caller, branch: str, content: str, revision: int = 0, **more: Any
) -> str:
    return await call(
        client,
        "update_memory",
        branch=branch,
        expected_revision=revision,
        content=content,
        **{"doc_type": "activeContext", "action": "replace_document", **more},
    )


# Access


async def test_requests_without_a_valid_key_are_rejected(
    server: Server, uow_factory: UnitOfWorkFactory
) -> None:
    expired, revoked = await server.key(mgl_be=True), await server.key(mgl_be=True)
    await server.keys.revoke(revoked[:16])
    async with uow_factory() as uow:
        await uow.session.execute(
            update(ApiKey)
            .where(ApiKey.prefix == expired[:16])
            .values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
        await uow.commit()

    async with httpx2.AsyncClient() as http:
        for key, message in (
            ("", "Missing"),
            ("vck_wrong", "Unknown"),
            (expired, "expired"),
            (revoked, "revoked"),
        ):
            for path in ("/mcp", "/mcp/"):
                response = await http.post(
                    server.url + path, headers={"X-API-Key": key}, json={}, follow_redirects=False
                )
                assert response.status_code == 401
                assert message in response.json()["message"]


async def test_paths_without_a_key(server: Server) -> None:
    async with httpx2.AsyncClient() as http:
        assert (await http.get(f"{server.url}/health/live")).status_code == 200
        assert (await http.get(f"{server.url}/health/ready")).status_code == 200
        discovery = await http.get(f"{server.url}/.well-known/oauth-protected-resource")
        assert discovery.status_code == 404


async def test_unknown_host_is_rejected(server: Server) -> None:
    key = await server.key(mgl_be=True)
    async with httpx2.AsyncClient() as http:
        response = await http.post(
            f"{server.url}/mcp",
            headers={"X-API-Key": key, "Host": "evil.example", "Accept": "application/json"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )
    assert response.status_code == 421


ARGUMENTS: dict[str, dict[str, Any]] = {
    "get_context": {},
    "search_memory": {"query": "x"},
    "read_memory": {"doc_type": "progress"},
    "update_memory": {
        "doc_type": "progress",
        "action": "replace_document",
        "expected_revision": 0,
        "content": "x",
    },
    "branch_memory": {"action": "list"},
}


async def test_no_tool_reaches_another_project(server: Server) -> None:
    async with server.client(await server.key(mgl_be=True)) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert tools == set(ARGUMENTS)

        for tool, arguments in ARGUMENTS.items():
            messages = [
                await call(client, tool, error=True, project_id=project, branch="main", **arguments)
                for project in ("other", "missing")
            ]
            assert all(message.startswith("permission_denied") for message in messages)
            assert messages[0].replace("other", "missing") == messages[1]


async def test_read_only_key_cannot_change_anything(server: Server) -> None:
    async with server.client(await server.key(mgl_be=False)) as client:
        await call(client, "get_context", branch="dev")
        await call(client, "branch_memory", branch="dev", action="list")

        for tool, arguments in (
            ("update_memory", ARGUMENTS["update_memory"]),
            ("branch_memory", {"action": "archive"}),
            ("branch_memory", {"action": "unarchive"}),
            ("branch_memory", {"action": "set_parent", "other_branch": "dev"}),
        ):
            message = await call(client, tool, error=True, branch="dev", **arguments)
            assert "can only read" in message


async def test_parallel_callers_keep_their_identity(server: Server) -> None:
    async def write_as(owner: str) -> str:
        async with server.client(await server.key(owner, mgl_be=True)) as client:
            await write(client, f"b-{owner}", "## A\n\ntext", create_branch=True)
            return await call(
                client, "read_memory", branch=f"b-{owner}", doc_type="activeContext", section="A"
            )

    owners = [f"user{number}" for number in range(6)]
    texts = await asyncio.gather(*(write_as(owner) for owner in owners))

    assert all(f"by {owner}" in text for owner, text in zip(owners, texts, strict=True))


# Working with memory


async def test_write_index_search_and_start_a_session(client: Caller) -> None:
    await write(client, "dev", "## Focus\n\nalpha work", head_commit=SHA_1)
    await write(client, "dev", "## L1\n\nalpha lesson", doc_type="lessons")

    async with asyncio.timeout(10):
        while "Still being indexed" in (
            found := await call(client, "search_memory", branch="dev", query="alpha")
        ):
            await asyncio.sleep(0.05)

    assert "activeContext > Focus" in found
    assert "alpha lesson" in found

    context = await call(client, "get_context", branch="feature/x", head_commit=SHA_2)
    assert "[project mgl-be, branch feature/x]" in context
    assert "no memory yet" in context
    assert "alpha work" in context
    assert f"git log --oneline {SHA_1[:10]}..HEAD" in context
    assert "- lessons (revision 1, from dev): L1" in context
    assert "alpha lesson" not in context
    assert "Up to date" in await call(client, "get_context", branch="dev", head_commit=SHA_1)


async def test_write_problems_are_explained(client: Caller) -> None:
    unknown = await call(
        client,
        "update_memory",
        error=True,
        branch="feature/x",
        **ARGUMENTS["update_memory"],
    )
    assert unknown.startswith("branch_not_found")
    assert "create_branch=true" in unknown

    await write(client, "dev", "## A\n\none")
    conflict = await call(
        client,
        "update_memory",
        error=True,
        branch="dev",
        **ARGUMENTS["update_memory"] | {"doc_type": "activeContext"},
    )
    assert conflict.startswith("revision_conflict")

    for action, needed in (
        ("replace_section", "section and content"),
        ("delete_section", "no content"),
        ("restore_revision", "restore"),
    ):
        message = await call(
            client,
            "update_memory",
            error=True,
            branch="dev",
            doc_type="activeContext",
            action=action,
            expected_revision=1,
            content="x",
        )
        assert needed in message

    detached = await call(client, "get_context", error=True, branch="HEAD")
    assert "detached" in detached


async def test_write_result_names_surprises(client: Caller) -> None:
    await write(client, "dev", "## A\n\none\n\n## B\n\ntwo")

    typo = await write(client, "dev", "text", 1, action="replace_section", section="a")
    assert "NEW sections: a." in typo
    lost = await write(client, "dev", "## A\n\nsk-" + "x" * 30, 2)
    assert "REMOVED sections: B; a." in lost
    assert "seems to contain a secret" in lost
    assert "x" * 30 not in lost
    shared = await write(client, "x", "## L\n\ntext", doc_type="lessons", create_branch=True)
    assert "visible on all branches" in shared

    history = await call(
        client, "read_memory", branch="dev", doc_type="activeContext", history=True
    )
    assert re.findall(r"- (\d):", history) == ["3", "2", "1"]
    await call(
        client,
        "update_memory",
        branch="dev",
        doc_type="activeContext",
        action="restore_revision",
        expected_revision=3,
        restore=1,
    )
    restored = await call(client, "read_memory", branch="dev", doc_type="activeContext")
    assert "two" in restored
    assert "revision 4" in restored


async def test_merge_and_archive_a_branch(client: Caller) -> None:
    await write(client, "dev", "## A\n\nold")
    await write(client, "x", "## A\n\nnew", create_branch=True)
    await write(client, "y", "## A\n\ny", create_branch=True, parent_branch="x")

    comparison = await call(client, "branch_memory", branch="x", action="compare")
    assert "expected_revision on dev: 1" in comparison
    assert "old" in comparison
    assert "new" in comparison

    listing = await call(
        client, "branch_memory", branch="y", action="set_parent", other_branch="dev"
    )
    assert "- y: inherits from dev" in listing
    listing = await call(client, "branch_memory", branch="x", action="archive")
    assert "- x: inherits from dev, archived" in listing
    assert "is archived" in await call(client, "get_context", branch="x")
    listing = await call(client, "branch_memory", branch="x", action="unarchive")
    assert "archived" not in listing


async def test_long_documents_are_cut_and_can_be_read_completely(client: Caller) -> None:
    lines = [f"line {number}" for number in range(8000)]
    await write(client, "dev", "## Big\n\n" + "\n".join(lines))

    context = await call(client, "get_context", branch="dev")
    assert len(context) < CONTEXT_MAX_CHARS + 1000
    assert "[CUT:" in context

    seen: list[str] = []
    page: int | None = 1

    while page:
        text = await call(
            client, "read_memory", branch="dev", doc_type="activeContext", section="Big", page=page
        )
        assert len(text) < PAGE_MAX_CHARS + 1000
        seen += re.findall(r"^line \d+$", text, flags=re.MULTILINE)
        following = re.search(r"Read on with page=(\d+)", text)
        page = int(following[1]) if following else None

    assert seen == lines


async def test_session_start_warns_before_the_key_expires(server: Server) -> None:
    issued = await server.keys.create(
        ApiKeyCreate(owner="lan", projects={"mgl-be": True}, expires_days=3)
    )
    async with server.client(issued.key.get_secret_value()) as client:
        assert "API key of lan expires" in await call(client, "get_context", branch="dev")


async def test_server_works_without_qdrant(
    database_url: str, projects: ProjectService, uow_factory: UnitOfWorkFactory
) -> None:
    async with serve(database_url, "http://127.0.0.1:1") as url:
        server = Server(url, ApiKeyService(uow_factory))
        async with server.client(await server.key(mgl_be=True)) as client:
            await write(client, "dev", "## A\n\nsaved")
            assert "saved" in await call(client, "get_context", branch="dev")
            message = await call(client, "search_memory", error=True, branch="dev", query="saved")
            assert message.startswith("search_unavailable")
