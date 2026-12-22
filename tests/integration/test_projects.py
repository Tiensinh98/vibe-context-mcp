import pytest

from app.core.errors import (
    BranchNotFoundError,
    InvalidInputError,
    ProjectExistsError,
    ProjectNotFoundError,
)
from app.schemas.projects import ProjectCreate
from app.services.memory import MemoryService
from app.services.projects import ProjectService
from tests.integration.helpers import CONTEXT, at, on


async def test_projects_are_registered_once(projects: ProjectService) -> None:
    await projects.register(ProjectCreate(project_id="other", default_branch="main"), author="lan")

    assert await projects.list_projects() == ["mgl-be", "other"]
    with pytest.raises(ProjectExistsError):
        await projects.register(
            ProjectCreate(project_id="mgl-be", default_branch="main"), author="lan"
        )


async def test_unknown_project_is_rejected(memory: MemoryService) -> None:
    with pytest.raises(ProjectNotFoundError):
        await memory.read_document(at("dev", "nope"), CONTEXT)
    with pytest.raises(ProjectNotFoundError):
        await memory.replace_document(on("dev", project="nope"), CONTEXT, "## A\n", author="minh")


async def test_writing_to_an_unknown_branch_needs_create_branch(
    projects: ProjectService, memory: MemoryService
) -> None:
    await memory.replace_document(on("feature/erp"), CONTEXT, "## A\n", author="minh")

    with pytest.raises(BranchNotFoundError, match="feature/erp"):
        await memory.replace_document(
            on("feature/epr", create=False), CONTEXT, "## A\n", author="minh"
        )

    assert [branch.name for branch in await projects.list_branches("mgl-be")] == [
        "dev",
        "feature/erp",
    ]


async def test_unknown_parent_creates_nothing(
    projects: ProjectService, memory: MemoryService
) -> None:
    with pytest.raises(BranchNotFoundError):
        await memory.replace_document(
            on("feature/a", parent="missing"), CONTEXT, "## A\n", author="minh"
        )

    assert len(await projects.list_branches("mgl-be")) == 1


async def test_parent_changes_cannot_build_a_cycle(
    projects: ProjectService, memory: MemoryService
) -> None:
    await memory.replace_document(on("a"), CONTEXT, "## A\n", author="minh")
    await memory.replace_document(on("b", parent="a"), CONTEXT, "## B\n", author="minh")

    for branch, parent in [("a", "b"), ("a", "a"), ("dev", "a")]:
        with pytest.raises(InvalidInputError):
            await projects.set_parent("mgl-be", branch, parent)

    await projects.set_parent("mgl-be", "b", "dev")
    assert {item.name: item.parent for item in await projects.list_branches("mgl-be")} == {
        "dev": None,
        "a": "dev",
        "b": "dev",
    }
