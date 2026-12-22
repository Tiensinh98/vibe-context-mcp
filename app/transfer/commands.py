"""The import and export use cases."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import InvalidInputError
from app.schemas.memory import MemoryTarget
from app.transfer.apply import apply_plans
from app.transfer.client import MemoryClient
from app.transfer.files import FILE_BY_DOC_TYPE
from app.transfer.git import GitRepository, Snapshot
from app.transfer.plan import BranchPlan, plan_branch, plan_default_branch
from app.transfer.report import Candidate, render_report


@dataclass(frozen=True, slots=True)
class ImportOptions:
    """What to import and how."""

    project_id: str
    default_branch: str
    branches: Sequence[str]
    write: bool = False
    overwrite: bool = False


async def import_memory(
    repository: GitRepository, client: MemoryClient | None, options: ImportOptions
) -> str:
    """Import the chosen branches and return the report.

    Args:
        repository: Where the files are read from.
        client: Without it, only git is examined.
        options: What to import.
    """
    default = await repository.read(await repository.resolve(options.default_branch))

    if not default.documents:
        raise InvalidInputError(f"{options.default_branch} has no memory files.")

    chosen = [name for name in options.branches if name != options.default_branch]
    plans = [
        plan_default_branch(options.default_branch, default),
        *[await _plan(repository, name, default) for name in dict.fromkeys(chosen)],
    ]
    candidates = await _find_candidates(repository, default, skip={*chosen, options.default_branch})
    outcomes = (
        await apply_plans(
            client,
            options.project_id,
            plans,
            write=options.write,
            overwrite=options.overwrite,
        )
        if client
        else []
    )

    return render_report(options.project_id, plans, outcomes, candidates, default.other_files)


async def export_memory(client: MemoryClient, target: MemoryTarget, folder: Path) -> list[Path]:
    """Write what a branch sees as Markdown files, in the layout that import reads.

    Raises:
        InvalidInputError: If the folder already contains something.
    """
    if await asyncio.to_thread(_has_content, folder):
        raise InvalidInputError(f"{folder} is not empty.")

    documents = await client.read_documents(target)
    files = {
        folder / FILE_BY_DOC_TYPE[doc_type]: document.text
        for doc_type, document in documents.items()
        if document.sections
    }
    await asyncio.to_thread(_write_files, files)

    return list(files)


async def _find_candidates(
    repository: GitRepository, default: Snapshot, *, skip: set[str]
) -> list[Candidate]:
    candidates: list[Candidate] = []

    for name in await repository.list_branches():
        if name in skip:
            continue

        plan = await _plan(repository, name, default)
        changed = [item.doc_type for item in plan.documents] + list(plan.needs_review)

        if changed:
            candidates.append(Candidate(name, tuple(changed)))

    return candidates


async def _plan(repository: GitRepository, branch: str, default: Snapshot) -> BranchPlan:
    commit = await repository.resolve(branch)
    base = await repository.merge_base(default.commit, commit)

    if base == commit:
        return BranchPlan(branch, commit)

    return plan_branch(
        branch,
        await repository.read(commit),
        await repository.read(base) if base else None,
        default,
    )


def _has_content(folder: Path) -> bool:
    return folder.exists() and any(folder.iterdir())


def _write_files(files: dict[Path, str]) -> None:
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{text.rstrip()}\n", encoding="utf-8")
