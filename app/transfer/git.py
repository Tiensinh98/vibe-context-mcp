"""Read memory files from git objects. Never touches the working tree or any ref."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import InvalidInputError
from app.models.enums import DocType
from app.transfer.files import FILE_BY_DOC_TYPE, MEMORY_FOLDER


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The memory files of one commit."""

    commit: str
    documents: dict[DocType, str]
    other_files: tuple[str, ...] = ()


class GitRepository:
    """Read-only access to a local clone."""

    def __init__(self, path: Path, *, remote: str) -> None:
        """Create the reader.

        Args:
            path: Any folder inside the clone.
            remote: Its branches are preferred over local ones, because they are what the team has.
        """
        self._path = path
        self._remote = remote

    async def resolve(self, branch: str) -> str:
        """Return the commit of a branch.

        Raises:
            InvalidInputError: If neither the remote nor the clone has it.
        """
        for ref in (f"refs/remotes/{self._remote}/{branch}", f"refs/heads/{branch}"):
            commit = await self._run("rev-parse", "--verify", "--quiet", ref, check=False)

            if commit:
                return commit

        raise InvalidInputError(f"Branch {branch!r} was not found in {self._path}.")

    async def list_branches(self) -> list[str]:
        """Return the branches of the remote, most recently changed first."""
        prefix = f"refs/remotes/{self._remote}/"
        output = await self._run(
            "for-each-ref", "--sort=-committerdate", "--format=%(refname)", prefix
        )

        return [name for ref in output.splitlines() if (name := ref.removeprefix(prefix)) != "HEAD"]

    async def merge_base(self, first: str, second: str) -> str | None:
        """Return the commit where two histories split, or `None` if they are unrelated."""
        return await self._run("merge-base", first, second, check=False) or None

    async def read(self, commit: str) -> Snapshot:
        """Read all memory files of a commit."""
        output = await self._run("ls-tree", "-r", "-z", "--name-only", commit, "--", MEMORY_FOLDER)
        paths = {path.removeprefix(f"{MEMORY_FOLDER}/") for path in output.split("\0") if path}
        documents = {
            doc_type: await self._run("show", f"{commit}:{MEMORY_FOLDER}/{file}", strip=False)
            for doc_type, file in FILE_BY_DOC_TYPE.items()
            if file in paths
        }

        return Snapshot(commit, documents, tuple(sorted(paths - set(FILE_BY_DOC_TYPE.values()))))

    async def _run(self, *arguments: str, check: bool = True, strip: bool = True) -> str:
        # `--literal-pathspecs` and full object names keep odd branch names from being options.
        process = await asyncio.create_subprocess_exec(
            "git",
            "--literal-pathspecs",
            "-C",
            str(self._path),
            *arguments,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        output, errors = await process.communicate()

        if process.returncode:
            if check:
                raise InvalidInputError(f"git failed: {errors.decode(errors='replace').strip()}")

            return ""

        try:
            text = output.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise InvalidInputError(f"git {arguments[-1]} is not UTF-8 text.") from error

        return text.strip() if strip else text
