"""Schemas for API keys and the caller they identify."""

import uuid
from datetime import datetime

from pydantic import Field, SecretStr

from app.core.constants import (
    KEY_DEFAULT_EXPIRY_DAYS,
    KEY_MAX_EXPIRY_DAYS,
    NAME_MAX_LENGTH,
)
from app.schemas.base import BaseSchema, RequestSchema, ResponseSchema
from app.schemas.projects import ProjectId


class Principal(BaseSchema):
    """The verified caller. `projects` maps each accessible project to its write permission."""

    key_id: uuid.UUID
    owner: str
    expires_at: datetime
    projects: dict[str, bool]


class ApiKeyCreate(RequestSchema):
    """A key to issue. `projects` maps each project to its write permission."""

    owner: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    projects: dict[ProjectId, bool] = Field(min_length=1)
    expires_days: int = Field(default=KEY_DEFAULT_EXPIRY_DAYS, ge=1, le=KEY_MAX_EXPIRY_DAYS)


class ApiKeyRead(ResponseSchema):
    """An issued key, identified by its prefix."""

    prefix: str
    owner: str
    projects: dict[str, bool]
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyIssued(ResponseSchema):
    """A new key. This is the only time the full key is available."""

    key: SecretStr
    prefix: str
    owner: str
    expires_at: datetime
