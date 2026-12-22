"""Projects and their branches."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import NAME_MAX_LENGTH
from app.models.base import Base


class Project(Base):
    """A registered project."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH), primary_key=True)
    default_branch: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Branch(Base):
    """A git branch that has memory. Only the default branch has no parent."""

    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("branches.id"), index=True)
    created_by: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    archived_at: Mapped[datetime | None]
