import asyncio

import pytest
from sqlalchemy import func, select

from app.core.errors import (
    BranchArchivedError,
    InvalidInputError,
    RevisionConflictError,
    RevisionNotFoundError,
    SectionNotFoundError,
)
from app.db.uow import UnitOfWorkFactory
from app.models import Branch, DocumentSection, IndexJob
from app.schemas.projects import ProjectCreate
from app.services.memory import MemoryService
from app.services.projects import ProjectService
from tests.integration.helpers import CONTEXT, LESSONS, PATTERNS, at, on, text

# Branch behaviour


async def test_branch_document_is_isolated(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\ndev work\n", author="minh")
    await memory.replace_document(
        on("feature/erp"), CONTEXT, "## Focus\n\nerp work\n", author="minh"
    )

    assert await text(memory, "dev", CONTEXT) == "## Focus\n\ndev work\n"
    assert await text(memory, "feature/erp", CONTEXT) == "## Focus\n\nerp work\n"


async def test_same_branch_name_in_two_projects_is_separate(
    projects: ProjectService, memory: MemoryService
) -> None:
    await projects.register(ProjectCreate(project_id="other", default_branch="dev"), author="lan")
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nmgl\n", author="minh")

    assert await text(memory, "dev", CONTEXT, project="other") == ""

    await memory.replace_document(
        on("dev", project="other"), CONTEXT, "## Focus\n\nother\n", author="minh"
    )
    assert await text(memory, "dev", CONTEXT) == "## Focus\n\nmgl\n"


async def test_unknown_branch_reads_the_default_branch(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\ndev work\n", author="minh")

    view = await memory.read_document(at("brand-new"), CONTEXT)

    assert (view.branch_known, view.revision) == (False, 0)
    assert view.sections[0].source_branch == "dev"


async def test_first_section_edit_keeps_the_inherited_context(memory: MemoryService) -> None:
    await memory.replace_document(
        on("dev"), CONTEXT, "## Focus\n\ndev\n\n## Rules\n\nr\n", author="minh"
    )
    await memory.update_section(on("feature/erp"), CONTEXT, "Focus", "erp", author="minh")

    assert await text(memory, "feature/erp", CONTEXT) == "## Focus\n\nerp\n\n## Rules\n\nr\n"
    assert await text(memory, "dev", CONTEXT) == "## Focus\n\ndev\n\n## Rules\n\nr\n"


async def test_overlay_stores_only_changes_and_follows_the_default_branch(
    memory: MemoryService, uow_factory: UnitOfWorkFactory
) -> None:
    await memory.replace_document(
        on("dev"), PATTERNS, "## Auth\n\nv1\n\n## Data\n\nv1\n\n## Old\n\nx\n", author="minh"
    )
    # A full rewrite from the branch: Auth changed, Old removed, New added.
    await memory.replace_document(
        on("feature/erp"),
        PATTERNS,
        "## Auth\n\nerp\n\n## Data\n\nv1\n\n## New\n\nn\n",
        author="minh",
    )
    await memory.update_section(on("dev", 1), PATTERNS, "Data", "v2", author="minh")

    view = await memory.read_document(at("feature/erp"), PATTERNS)

    assert view.text == "## Auth\n\nerp\n\n## Data\n\nv2\n\n## New\n\nn\n"
    assert [section.source_branch for section in view.sections] == [
        "feature/erp",
        "dev",
        "feature/erp",
    ]
    async with uow_factory() as uow:
        assert await uow.session.scalar(select(func.count()).select_from(DocumentSection)) == 3 + 3


async def test_overlay_section_can_be_hidden_and_brought_back(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), PATTERNS, "## A\n\na\n\n## B\n\nb\n", author="minh")
    await memory.delete_section(on("feature/x"), PATTERNS, "A", author="minh")
    assert await text(memory, "feature/x", PATTERNS) == "## B\n\nb\n"
    assert await text(memory, "dev", PATTERNS) == "## A\n\na\n\n## B\n\nb\n"

    await memory.replace_document(
        on("feature/x", 1), PATTERNS, "## A\n\na\n\n## B\n\nb\n", author="minh"
    )
    assert await text(memory, "feature/x", PATTERNS) == "## A\n\na\n\n## B\n\nb\n"


async def test_overlay_chain_goes_through_the_parent_until_it_is_archived(
    projects: ProjectService, memory: MemoryService
) -> None:
    await memory.replace_document(on("dev"), PATTERNS, "## A\n\ndev\n", author="minh")
    await memory.update_section(on("parent"), PATTERNS, "A", "parent", author="minh")
    await memory.update_section(on("child", parent="parent"), PATTERNS, "B", "child", author="minh")
    assert await text(memory, "child", PATTERNS) == "## A\n\nparent\n\n## B\n\nchild\n"

    await projects.set_archived("mgl-be", "parent", archived=True)

    assert await text(memory, "child", PATTERNS) == "## A\n\ndev\n\n## B\n\nchild\n"


async def test_shared_document_is_the_same_everywhere(memory: MemoryService) -> None:
    result = await memory.update_section(
        on("feature/x", create=False), LESSONS, "L1", "rule", author="minh"
    )

    assert result.stored_on == "dev"
    view = await memory.read_document(at("feature/y"), LESSONS)
    assert (view.text, view.revision) == ("## L1\n\nrule\n", 1)


async def test_archived_branch_is_read_only(
    projects: ProjectService, memory: MemoryService
) -> None:
    await memory.replace_document(on("old"), CONTEXT, "## A\n\nx\n", author="minh")
    await projects.set_archived("mgl-be", "old", archived=True)

    with pytest.raises(BranchArchivedError):
        await memory.update_section(on("old", 1), CONTEXT, "A", "y", author="minh")
    assert await text(memory, "old", CONTEXT) == "## A\n\nx\n"

    await projects.set_archived("mgl-be", "old", archived=False)
    await memory.update_section(on("old", 1), CONTEXT, "A", "y", author="minh")
    with pytest.raises(InvalidInputError):
        await projects.set_archived("mgl-be", "dev", archived=True)


# Revisions


async def test_stale_write_is_rejected_and_changes_nothing(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n\n1\n", author="minh")
    await memory.update_section(on("dev", 1), CONTEXT, "A", "2", author="lan")

    with pytest.raises(RevisionConflictError) as error:
        await memory.update_section(on("dev", 1), CONTEXT, "A", "3", author="minh")

    assert error.value.details == {"expected": 1, "current": 2}
    assert await text(memory, "dev", CONTEXT) == "## A\n\n2\n"


@pytest.mark.parametrize("branch", ["dev", "feature/new"])
async def test_only_one_parallel_first_write_wins(memory: MemoryService, branch: str) -> None:
    results = await asyncio.gather(
        *(
            memory.replace_document(on(branch), CONTEXT, f"## A\n\nuser{i}\n", author=f"user{i}")
            for i in range(5)
        ),
        return_exceptions=True,
    )

    winners = [i for i, result in enumerate(results) if not isinstance(result, BaseException)]
    assert len(winners) == 1
    assert sum(isinstance(result, RevisionConflictError) for result in results) == 4
    assert await text(memory, branch, CONTEXT) == f"## A\n\nuser{winners[0]}\n"


async def test_overlapping_update_waits_and_is_rejected(
    memory: MemoryService, uow_factory: UnitOfWorkFactory
) -> None:
    await memory.replace_document(on("dev"), LESSONS, "## A\n\n1\n", author="minh")

    async with uow_factory() as uow:
        dev = await uow.session.scalar(select(Branch.id).where(Branch.name == "dev"))
        assert dev is not None
        document = await uow.documents.lock(dev, LESSONS, author="lan")
        second = asyncio.create_task(
            memory.update_section(on("dev", 1), LESSONS, "A", "3", author="minh")
        )
        await asyncio.wait([second], timeout=0.5)
        assert not second.done(), "the second write must wait for the first one"
        await uow.documents.save_revision(document, {"A": "## A\n\n2"}, author="lan", commit=None)
        await uow.commit()

    with pytest.raises(RevisionConflictError):
        await second
    assert await text(memory, "dev", LESSONS) == "## A\n\n2\n"


async def test_unchanged_sections_keep_their_author(memory: MemoryService) -> None:
    await memory.replace_document(
        on("dev", commit="aaaaaaa"), LESSONS, "## A\n\n1\n\n## B\n\n1\n", author="minh"
    )
    await memory.update_section(on("dev", 1, commit="bbbbbbb"), LESSONS, "B", "2", author="lan")

    sections = (await memory.read_document(at("dev"), LESSONS)).sections

    assert [(item.author, item.commit) for item in sections] == [
        ("minh", "aaaaaaa"),
        ("lan", "bbbbbbb"),
    ]


async def test_same_content_creates_no_revision(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n\n1\n", author="minh")

    result = await memory.replace_document(on("dev", 1), CONTEXT, "## A\n\n1\n\n", author="minh")

    assert (result.changed, result.revision) == (False, 1)


async def test_sections_can_be_reordered(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n\n## B\n", author="minh")
    await memory.replace_document(on("dev", 1), CONTEXT, "## B\n\n## A\n", author="minh")

    assert await text(memory, "dev", CONTEXT) == "## B\n\n## A\n"


async def test_history_can_be_restored(memory: MemoryService) -> None:
    await memory.replace_document(
        on("dev", commit="aaaaaaa"), CONTEXT, "## A\n\n1\n\n## B\n\nb\n", author="minh"
    )
    await memory.replace_document(on("dev", 1), CONTEXT, "## A\n\n2\n", author="lan")

    result = await memory.restore_revision(on("dev", 2), CONTEXT, 1, author="minh")

    assert result.revision == 3
    assert await text(memory, "dev", CONTEXT) == "## A\n\n1\n\n## B\n\nb\n"
    history = await memory.list_revisions(at("dev"), CONTEXT)
    assert [(item.revision, item.author) for item in history] == [
        (3, "minh"),
        (2, "lan"),
        (1, "minh"),
    ]
    with pytest.raises(RevisionNotFoundError):
        await memory.restore_revision(on("dev", 3), CONTEXT, 99, author="minh")
    assert await memory.list_revisions(at("dev"), PATTERNS) == []


async def test_bad_edits_are_rejected(memory: MemoryService) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n", author="minh")

    with pytest.raises(SectionNotFoundError, match="A"):
        await memory.delete_section(on("dev", 1), CONTEXT, "missing", author="minh")
    with pytest.raises(InvalidInputError):
        await memory.replace_document(on("dev", 1), CONTEXT, "  \n", author="minh")
    with pytest.raises(InvalidInputError):
        await memory.update_section(on("dev", 1), CONTEXT, "A", " ", author="minh")


async def test_each_changed_document_has_one_index_job(
    memory: MemoryService, uow_factory: UnitOfWorkFactory
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n\n1\n", author="minh")
    await memory.update_section(on("dev", 1), CONTEXT, "A", "2", author="minh")
    await memory.replace_document(on("dev"), LESSONS, "## L\n", author="minh")

    async with uow_factory() as uow:
        revisions = (
            await uow.session.scalars(select(IndexJob.revision).order_by(IndexJob.revision))
        ).all()

    assert revisions == [1, 2]


# Merge


async def test_compare_lists_what_the_source_would_bring(memory: MemoryService) -> None:
    await memory.replace_document(
        on("dev"), CONTEXT, "## Focus\n\ndev\n\n## Same\n\ns\n\n## Dev only\n\nd\n", author="minh"
    )
    await memory.replace_document(on("dev"), PATTERNS, "## A\n\na\n\n## B\n\nb\n", author="minh")
    await memory.replace_document(
        on("feature/x"), CONTEXT, "## Focus\n\nx\n\n## Same\n\ns\n", author="minh"
    )
    await memory.replace_document(on("feature/x"), PATTERNS, "## A\n\nchanged\n", author="minh")

    differences = await memory.compare_branches("mgl-be", source="feature/x", target="dev")

    assert [
        (item.doc_type, item.key, item.source_text, item.target_text) for item in differences
    ] == [
        (CONTEXT, "Focus", "## Focus\n\nx", "## Focus\n\ndev"),
        (CONTEXT, "Dev only", None, "## Dev only\n\nd"),
        (PATTERNS, "A", "## A\n\nchanged", "## A\n\na"),
        (PATTERNS, "B", None, "## B\n\nb"),
    ]
    assert {item.target_revision for item in differences} == {1}
