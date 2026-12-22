"""Schemas for projects and branches."""

import re
from typing import Annotated

from pydantic import AfterValidator, Field

from app.core.constants import NAME_MAX_LENGTH
from app.schemas.base import RequestSchema, ResponseSchema


def _check_branch_name(name: str) -> str:
    if not name or name == "HEAD":
        raise ValueError("the checkout is detached: pass the branch name explicitly")

    if re.search(r"\s", name):
        raise ValueError("a branch name cannot contain spaces")

    return name


ProjectId = Annotated[
    str,
    Field(
        max_length=NAME_MAX_LENGTH,
        pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$",
        description="Registered project ID, for example 'mgl-be'.",
    ),
]
BranchName = Annotated[
    str,
    Field(max_length=NAME_MAX_LENGTH, description="Output of `git branch --show-current`."),
    AfterValidator(_check_branch_name),
]


class ProjectCreate(RequestSchema):
    """A project to register, together with its default branch."""

    project_id: ProjectId
    default_branch: BranchName


class BranchRead(ResponseSchema):
    """A branch that has memory. Only the default branch has no parent."""

    name: str
    parent: str | None
    archived: bool
