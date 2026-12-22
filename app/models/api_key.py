"""API keys and what they may access."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import KEY_HASH_LENGTH, KEY_PREFIX_LENGTH, NAME_MAX_LENGTH
from app.models.base import Base


class ApiKey(Base):
    """An API key. Only the hash is stored."""

    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    prefix: Mapped[str] = mapped_column(String(KEY_PREFIX_LENGTH))
    key_hash: Mapped[str] = mapped_column(String(KEY_HASH_LENGTH), unique=True)
    owner: Mapped[str] = mapped_column(String(NAME_MAX_LENGTH), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class ApiKeyPermission(Base):
    """Access of one key to one project. Every row grants read; `can_write` adds write."""

    __tablename__ = "api_key_permissions"

    api_key_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    can_write: Mapped[bool] = mapped_column(default=False)
