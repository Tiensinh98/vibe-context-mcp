import pytest
from pydantic import ValidationError

from app.schemas.memory import MemoryTarget, WriteTarget
from app.schemas.projects import ProjectCreate


@pytest.mark.parametrize("project_id", ["", "MGL", "a b", "a--b", "-a", "a" * 256])
def test_bad_project_ids_are_rejected(project_id: str) -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(project_id=project_id, default_branch="main")


@pytest.mark.parametrize("branch", ["", "  ", "HEAD", "a b", "a" * 256])
def test_detached_or_malformed_branches_are_rejected(branch: str) -> None:
    with pytest.raises(ValidationError):
        MemoryTarget(project_id="mgl-be", branch=branch)


@pytest.mark.parametrize("commit", ["not-a-sha", "abc", "A" * 40, "a" * 41])
def test_bad_commits_are_rejected(commit: str) -> None:
    with pytest.raises(ValidationError):
        WriteTarget(project_id="mgl-be", branch="dev", expected_revision=0, commit=commit)


def test_unknown_fields_are_rejected_and_spaces_removed() -> None:
    assert MemoryTarget(project_id="mgl-be", branch=" feature/@x\n").branch == "feature/@x"

    with pytest.raises(ValidationError, match="author"):
        MemoryTarget.model_validate({"project_id": "mgl-be", "branch": "dev", "author": "x"})
