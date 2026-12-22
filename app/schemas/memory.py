"""Schemas for reading and writing memory documents."""

from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.core.constants import COMMIT_MAX_LENGTH, CONTENT_MAX_CHARS
from app.models.enums import DocType
from app.schemas.base import RequestSchema, ResponseSchema
from app.schemas.projects import BranchName, ProjectId
from app.utils.markdown import join_sections

CommitSha = Annotated[str, Field(pattern=rf"^[0-9a-f]{{7,{COMMIT_MAX_LENGTH}}}$")]


class MemoryTarget(RequestSchema):
    """The project and branch a request is about."""

    project_id: ProjectId
    branch: BranchName


class WriteTarget(MemoryTarget):
    """Where a write goes and which revision it is based on."""

    expected_revision: int = Field(ge=0, description="Revision last read; 0 if there is none.")
    commit: CommitSha | None = None
    create_branch: bool = False
    parent: BranchName | None = None


class DocumentWrite(WriteTarget):
    """A whole document to store."""

    content: str = Field(min_length=1, max_length=CONTENT_MAX_CHARS)


class WriteResult(ResponseSchema):
    """Outcome of a write. `stored_on` is the default branch for shared documents."""

    project_id: str
    branch: str
    stored_on: str
    doc_type: DocType
    revision: int
    changed: bool
    added_sections: list[str]
    removed_sections: list[str]


class SectionRead(ResponseSchema):
    """One section as seen from a branch, with the branch it comes from."""

    key: str
    text: str
    source_branch: str
    author: str
    commit: str | None
    updated_at: datetime


class DocumentRead(ResponseSchema):
    """A document as seen from a branch. Send `revision` back when writing.

    `commit` is where the nearest stored version was last confirmed, on this branch or a parent.
    """

    project_id: str
    branch: str
    branch_known: bool
    doc_type: DocType
    revision: int
    commit: str | None
    sections: list[SectionRead]

    @property
    def text(self) -> str:
        """The whole document as Markdown, or an empty string."""
        return join_sections(section.text for section in self.sections) if self.sections else ""


class RevisionRead(ResponseSchema):
    """One history entry of a document."""

    revision: int
    author: str
    commit: str | None
    created_at: datetime


class SectionDifference(ResponseSchema):
    """A section that differs between two branches. `None` means it is missing on that side."""

    doc_type: DocType
    key: str
    source_text: str | None
    target_text: str | None
    target_revision: int
