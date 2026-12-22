"""Entry point: `python -m app.cli`. Run it where the database is reachable."""

import argparse
import asyncio
import sys
from collections.abc import Sequence

from pydantic import ValidationError

from app.cli.commands import build_parser
from app.container import build_container
from app.core.config import get_settings
from app.core.errors import AppError


async def execute(arguments: argparse.Namespace) -> list[str]:
    """Run the chosen command and return the lines to show."""
    container = build_container(get_settings())

    try:
        lines: list[str] = await arguments.run(container, arguments)
        return lines
    finally:
        await container.aclose()


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line, run the command and return the exit code."""
    arguments = build_parser().parse_args(argv)

    try:
        lines = asyncio.run(execute(arguments))
    except AppError as error:
        sys.stderr.write(f"Error: {error.message}\n")
        return 1
    except ValidationError as error:
        problems = "; ".join(f"{item['loc'][0]}: {item['msg']}" for item in error.errors())
        sys.stderr.write(f"Error: {problems}\n")
        return 1

    sys.stdout.write("\n".join(lines) + "\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
