"""Issue, check and revoke API keys."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from app.core.constants import KEY_LAST_USED_SECONDS, KEY_PREFIX_LENGTH
from app.core.errors import (
    AuthenticationError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    ProjectNotFoundError,
)
from app.db.uow import UnitOfWork, UnitOfWorkFactory
from app.models import ApiKey
from app.schemas.api_keys import ApiKeyCreate, ApiKeyIssued, ApiKeyRead, Principal

_KEY_MARKER = "vck_"
_KEY_BYTES = 32


class ApiKeyService:
    """Use cases on API keys. Only a hash is stored, so a lost key cannot be recovered."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        """Create the service.

        Args:
            uow_factory: From `app.db.uow.unit_of_work_factory`.
        """
        self._uow_factory = uow_factory

    async def authenticate(self, key: str) -> Principal:
        """Return who a key belongs to and what it may access.

        Raises:
            AuthenticationError: If the key is missing, unknown, revoked or expired.
        """
        if not key:
            raise AuthenticationError("Missing API key. Send it in the X-API-Key header.")

        now = datetime.now(UTC)

        async with self._uow_factory() as uow:
            row = await uow.api_keys.find_by_hash(_hash(key))

            if row is None:
                raise AuthenticationError("Unknown API key.")

            if row.revoked_at is not None:
                raise AuthenticationError(f"API key {row.prefix} was revoked. Ask for a new one.")

            if row.expires_at <= now:
                raise AuthenticationError(
                    f"API key {row.prefix} expired on {row.expires_at:%Y-%m-%d}. Ask for a new one."
                )

            permissions = await uow.api_keys.load_permissions([row])

            if (
                row.last_used_at is None
                or (now - row.last_used_at).total_seconds() > KEY_LAST_USED_SECONDS
            ):
                await uow.api_keys.touch(row, now)
                await uow.commit()

            return Principal(
                key_id=row.id,
                owner=row.owner,
                expires_at=row.expires_at,
                projects=permissions[row],
            )

    async def create(self, payload: ApiKeyCreate) -> ApiKeyIssued:
        """Issue a key.

        Raises:
            ProjectNotFoundError: If a project is not registered.
        """
        async with self._uow_factory() as uow:
            issued = await _issue(uow, payload)
            await uow.commit()

            return issued

    async def list_keys(self) -> list[ApiKeyRead]:
        """Return all keys, including expired and revoked ones."""
        async with self._uow_factory() as uow:
            permissions = await uow.api_keys.load_permissions(await uow.api_keys.list_all())

            return [
                ApiKeyRead(
                    prefix=key.prefix,
                    owner=key.owner,
                    projects=projects,
                    created_at=key.created_at,
                    expires_at=key.expires_at,
                    last_used_at=key.last_used_at,
                    revoked_at=key.revoked_at,
                )
                for key, projects in permissions.items()
            ]

    async def revoke(self, prefix: str) -> None:
        """Block a key immediately. Revoking it again changes nothing.

        Raises:
            NotFoundError: If no key has this prefix.
        """
        async with self._uow_factory() as uow:
            row = await _require(uow, prefix)
            row.revoked_at = row.revoked_at or datetime.now(UTC)
            await uow.commit()

    async def rotate(self, prefix: str, *, expires_days: int) -> ApiKeyIssued:
        """Issue a new key with the same owner and projects. The old one keeps working.

        Raises:
            InvalidInputError: If the key was revoked.
            NotFoundError: If no key has this prefix.
        """
        async with self._uow_factory() as uow:
            row = await _require(uow, prefix)

            if row.revoked_at is not None:
                raise InvalidInputError(f"Key {prefix} was revoked. Create a new key instead.")

            projects = (await uow.api_keys.load_permissions([row]))[row]
            issued = await _issue(
                uow, ApiKeyCreate(owner=row.owner, projects=projects, expires_days=expires_days)
            )
            await uow.commit()

            return issued


def require_read(principal: Principal, project_id: str) -> None:
    """Check read access. Unknown and forbidden projects give the same error.

    Raises:
        PermissionDeniedError: If the key has no access to the project.
    """
    if project_id not in principal.projects:
        available = ", ".join(principal.projects) or "none"
        raise PermissionDeniedError(
            f"Project {project_id!r} does not exist or this API key cannot access it. "
            f"Accessible projects: {available}. The right project_id is in the CLAUDE.md of the "
            "repository."
        )


def require_write(principal: Principal, project_id: str) -> None:
    """Check write access.

    Raises:
        PermissionDeniedError: If the key may not write to the project.
    """
    require_read(principal, project_id)

    if not principal.projects[project_id]:
        raise PermissionDeniedError(f"This API key can only read project {project_id!r}.")


async def _issue(uow: UnitOfWork, payload: ApiKeyCreate) -> ApiKeyIssued:
    for project_id in payload.projects:
        if await uow.projects.get(project_id) is None:
            raise ProjectNotFoundError(project_id)

    key = f"{_KEY_MARKER}{secrets.token_urlsafe(_KEY_BYTES)}"
    row = uow.api_keys.add(
        ApiKey(
            prefix=key[:KEY_PREFIX_LENGTH],
            key_hash=_hash(key),
            owner=payload.owner,
            expires_at=datetime.now(UTC) + timedelta(days=payload.expires_days),
        )
    )
    # The permissions refer to the key, so the key must be inserted first.
    await uow.flush()

    for project_id, can_write in payload.projects.items():
        uow.api_keys.add_permission(row, project_id, can_write=can_write)

    return ApiKeyIssued(
        key=SecretStr(key), prefix=row.prefix, owner=row.owner, expires_at=row.expires_at
    )


async def _require(uow: UnitOfWork, prefix: str) -> ApiKey:
    row = await uow.api_keys.find_by_prefix(prefix)

    if row is None:
        raise NotFoundError(f"No API key has the prefix {prefix!r}.")

    return row


def _hash(key: str) -> str:
    """A fast hash is enough: keys are 256 random bits, so they cannot be guessed."""
    return hashlib.sha256(key.encode()).hexdigest()
