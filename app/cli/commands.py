"""The admin commands. Each returns the lines to show."""

import argparse
from datetime import UTC, datetime

from app.container import Container
from app.core.constants import KEY_DEFAULT_EXPIRY_DAYS
from app.schemas.api_keys import ApiKeyCreate, ApiKeyIssued, ApiKeyRead
from app.schemas.projects import ProjectCreate

_ACCESS = {"r": False, "rw": True}


def build_parser() -> argparse.ArgumentParser:
    """Define all commands. The chosen one is stored in `run`."""
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    groups = parser.add_subparsers(required=True)

    project = groups.add_parser("project", help="manage projects").add_subparsers(required=True)
    add = project.add_parser("add", help="register a project")
    add.add_argument("project_id")
    add.add_argument("--default-branch", required=True)
    add.set_defaults(run=add_project)
    project.add_parser("list", help="list projects").set_defaults(run=list_projects)

    key = groups.add_parser("key", help="manage API keys").add_subparsers(required=True)
    create = key.add_parser("create", help="issue a key; it is shown only once")
    create.add_argument("--owner", required=True, help="the person who will use the key")
    create.add_argument(
        "--projects",
        required=True,
        type=parse_projects,
        help="access per project, for example 'mgl-be:rw,other:r'",
    )
    create.add_argument("--expires-days", type=int, default=KEY_DEFAULT_EXPIRY_DAYS)
    create.set_defaults(run=create_key)
    key.add_parser("list", help="list keys").set_defaults(run=list_keys)
    revoke = key.add_parser("revoke", help="block a key immediately")
    revoke.add_argument("prefix")
    revoke.set_defaults(run=revoke_key)
    rotate = key.add_parser("rotate", help="issue a new key with the same owner and projects")
    rotate.add_argument("prefix")
    rotate.add_argument("--expires-days", type=int, default=KEY_DEFAULT_EXPIRY_DAYS)
    rotate.set_defaults(run=rotate_key)

    reindex = groups.add_parser("reindex", help="index all documents again")
    reindex.set_defaults(run=reindex_all)

    return parser


def parse_projects(value: str) -> dict[str, bool]:
    """Read `project:r` or `project:rw` entries, separated by commas."""
    projects: dict[str, bool] = {}

    for entry in value.split(","):
        project_id, _, access = entry.strip().partition(":")

        if access not in _ACCESS:
            raise argparse.ArgumentTypeError(f"{entry!r} must end with ':r' or ':rw'")

        projects[project_id] = _ACCESS[access]

    return projects


async def add_project(container: Container, arguments: argparse.Namespace) -> list[str]:
    """Register a project."""
    payload = ProjectCreate(
        project_id=arguments.project_id, default_branch=arguments.default_branch
    )
    await container.projects.register(payload, author="admin")

    return [f"Registered {payload.project_id}, default branch {payload.default_branch}."]


async def list_projects(container: Container, _: argparse.Namespace) -> list[str]:
    """List all projects."""
    return await container.projects.list_projects() or ["No projects."]


async def create_key(container: Container, arguments: argparse.Namespace) -> list[str]:
    """Issue a key."""
    payload = ApiKeyCreate(
        owner=arguments.owner, projects=arguments.projects, expires_days=arguments.expires_days
    )

    return _show_issued(await container.api_keys.create(payload))


async def list_keys(container: Container, _: argparse.Namespace) -> list[str]:
    """List all keys without their secret part."""
    return [_describe(key) for key in await container.api_keys.list_keys()] or ["No keys."]


async def revoke_key(container: Container, arguments: argparse.Namespace) -> list[str]:
    """Block a key."""
    await container.api_keys.revoke(arguments.prefix)

    return [f"Revoked {arguments.prefix}."]


async def rotate_key(container: Container, arguments: argparse.Namespace) -> list[str]:
    """Issue a replacement for a key."""
    issued = await container.api_keys.rotate(arguments.prefix, expires_days=arguments.expires_days)

    return [
        *_show_issued(issued),
        f"The old key still works. When the new one is in use: key revoke {arguments.prefix}",
    ]


async def reindex_all(container: Container, _: argparse.Namespace) -> list[str]:
    """Queue all documents for indexing."""
    await container.indexing.reindex_all()

    return ["All documents are queued. The server indexes them in the background."]


def _show_issued(issued: ApiKeyIssued) -> list[str]:
    return [
        f"Key for {issued.owner}, valid until {issued.expires_at:%Y-%m-%d}. "
        "It is shown only now, so store it safely:",
        issued.key.get_secret_value(),
    ]


def _describe(key: ApiKeyRead) -> str:
    projects = ",".join(f"{name}:{'rw' if write else 'r'}" for name, write in key.projects.items())
    used = f"{key.last_used_at:%Y-%m-%d}" if key.last_used_at else "never"
    state = f"valid until {key.expires_at:%Y-%m-%d}"

    if key.expires_at <= datetime.now(UTC):
        state = f"EXPIRED {key.expires_at:%Y-%m-%d}"

    if key.revoked_at:
        state = f"REVOKED {key.revoked_at:%Y-%m-%d}"

    return f"{key.prefix}  {key.owner}  {projects}  {state}  last used {used}"
