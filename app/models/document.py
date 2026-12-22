"""Memory documents, their sections, history and search index queue."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import COMMIT_MAX_LENGTH, NAME_MAX_LENGTH
from app.models.base import Base


class Document(Base):
    """One memory document as stored by one branch. Revision 0 means nothing was written yet."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("branch_id", "doc_type"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"))
    doc_type: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    revision: Mapped[int] = mapped_column(default=0)
    author: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    commit: Mapped[str | None] = mapped_column(String(COMMIT_MAX_LENGTH))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DocumentSection(Base):
    """One `##` section. A null text hides the inherited section on this branch."""

    __tablename__ = "sections"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    position: Mapped[int]
    text: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int]
    author: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    commit: Mapped[str | None] = mapped_column(String(COMMIT_MAX_LENGTH))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Revision(Base):
    """Snapshot of the sections a branch stored at one revision, for history and restore."""

    __tablename__ = "revisions"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(primary_key=True)
    author: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    commit: Mapped[str | None] = mapped_column(String(COMMIT_MAX_LENGTH))
    sections: Mapped[list[dict[str, str | None]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class IndexJob(Base):
    """A document waiting to be indexed for search. At most one job per document."""

    __tablename__ = "index_jobs"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int]
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    last_error: Mapped[str | None] = mapped_column(Text)
