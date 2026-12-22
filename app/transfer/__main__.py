"""Entry point: `python -m app.transfer`. Needs git and the server, but no database access."""

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path

from pydantic import SecretStr, ValidationError

from app.core.errors import AppError, InvalidInputError
from app.schemas.memory import MemoryTarget
from app.transfer.client import MemoryClient
from app.transfer.commands import ImportOptions, export_memory, import_memory
from app.transfer.git import GitRepository

KEY_VARIABLE = "VIBE_CONTEXT_API_KEY"


def build_parser() -> argparse.ArgumentParser:
    """Define the commands."""
    parser = argparse.ArgumentParser(
        prog="python -m app.transfer",
        description=f"Import and export project memory. The API key is read from {KEY_VARIABLE}.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    load = commands.add_parser("import", help="read memory files from git; dry run by default")
    load.add_argument("--repo", type=Path, required=True, help="a local clone; it is only read")
    load.add_argument("--remote", default="origin")
    load.add_argument("--project", required=True)
    load.add_argument("--default-branch", required=True)
    load.add_argument(
        "--branch", action="append", default=[], help="also import this branch; repeatable"
    )
    load.add_argument(
        "--server", help="compare with this server, for example http://localhost:8000"
    )
    load.add_argument("--write", action="store_true", help="really import")
    load.add_argument("--overwrite", action="store_true", help="replace differing versions")
    load.add_argument("--report", type=Path, help="write the report to this file")

    save = commands.add_parser("export", help="write what a branch sees as Markdown files")
    save.add_argument("--server", required=True)
    save.add_argument("--project", required=True)
    save.add_argument("--branch", required=True)
    save.add_argument("--folder", type=Path, required=True, help="a new or empty folder")

    return parser


async def execute(arguments: argparse.Namespace) -> str:
    """Run the chosen command and return the text to show."""
    if arguments.command == "export":
        async with _client(arguments.server) as client:
            target = MemoryTarget(project_id=arguments.project, branch=arguments.branch)
            files = await export_memory(client, target, arguments.folder)
            return "".join(f"{path}\n" for path in files)

    if arguments.write and not arguments.server:
        raise InvalidInputError("--write needs --server.")

    options = ImportOptions(
        project_id=arguments.project,
        default_branch=arguments.default_branch,
        branches=arguments.branch,
        write=arguments.write,
        overwrite=arguments.overwrite,
    )
    repository = GitRepository(arguments.repo, remote=arguments.remote)

    async with _client(arguments.server) if arguments.server else nullcontext() as client:
        return await import_memory(repository, client, options)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line, run the command and return the exit code."""
    arguments = build_parser().parse_args(argv)

    try:
        text = asyncio.run(execute(arguments))
    except (AppError, ValidationError) as error:
        sys.stderr.write(f"Error: {error}\n")
        return 1

    if arguments.command == "import" and arguments.report:
        arguments.report.write_text(text, encoding="utf-8")
        text = f"Report: {arguments.report}\n"

    sys.stdout.write(text)

    return 0


def _client(server: str) -> MemoryClient:
    key = os.environ.get(KEY_VARIABLE, "")

    if not key:
        raise InvalidInputError(f"Set {KEY_VARIABLE} to your API key.")

    return MemoryClient(server, SecretStr(key))


if __name__ == "__main__":
    sys.exit(main())
