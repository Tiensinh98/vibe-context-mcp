"""Schemas for the search index and its results."""

import uuid
from datetime import datetime

from pydantic import Field

from app.core.constants import SEARCH_DEFAULT_LIMIT, SEARCH_MAX_LIMIT
from app.models.enums import DocType
from app.schemas.base import BaseSchema, ResponseSchema
from app.schemas.memory import MemoryTarget


class SearchRequest(MemoryTarget):
    """A question about the memory of one branch."""

    query: str = Field(min_length=1, max_length=1000, description="Search text, in English.")
    doc_types: list[DocType] | None = Field(
        default=None,
        min_length=1,
        description="Only these documents. When omitted: all except archives.",
    )
    limit: int = Field(default=SEARCH_DEFAULT_LIMIT, ge=1, le=SEARCH_MAX_LIMIT)


class SearchHit(ResponseSchema):
    """The best matching excerpt of one section."""

    doc_type: DocType
    section: str
    source_branch: str
    commit: str | None
    updated_at: datetime
    excerpt: str


class SearchResult(ResponseSchema):
    """Hits, best first. Recent changes to `not_indexed_yet` documents may be missing."""

    project_id: str
    branch: str
    branch_known: bool
    hits: list[SearchHit]
    not_indexed_yet: list[DocType]


class ChunkPayload(BaseSchema):
    """What the index stores next to the vectors of one chunk."""

    project_id: str
    branch: str
    document_id: uuid.UUID
    doc_type: DocType
    section: str
    section_path: str
    revision: int
    author: str
    commit: str | None
    updated_at: datetime
    text: str
    fingerprint: str


class IndexedChunk(BaseSchema):
    """A chunk ready to be stored."""

    id: uuid.UUID
    vector: list[float]
    search_text: str
    payload: ChunkPayload


class SearchSource(BaseSchema):
    """One stored document that a branch sees, without the sections that are overridden."""

    branch: str
    doc_type: DocType
    excluded_sections: list[str]
