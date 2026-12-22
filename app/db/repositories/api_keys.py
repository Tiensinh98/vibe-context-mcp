"""Queries on API keys and their permissions."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.base import SqlAlchemyRepository
from app.models import ApiKey, ApiKeyPermission


class ApiKeyRepository(SqlAlchemyRepository[ApiKey]):
    """Issued API keys."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, ApiKey)

    def add_permission(self, key: ApiKey, project_id: str, *, can_write: bool) -> None:
        """Stage access of a key to one project. Flush the key first."""
        self._session.add(
            ApiKeyPermission(api_key_id=key.id, project_id=project_id, can_write=can_write)
        )

    async def find_by_hash(self, key_hash: str) -> ApiKey | None:
        """Load the key with this hash."""
        return (
            await self._session.scalars(select(ApiKey).where(ApiKey.key_hash == key_hash))
        ).one_or_none()

    async def find_by_prefix(self, prefix: str) -> ApiKey | None:
        """Load the key with this prefix."""
        return (
            await self._session.scalars(select(ApiKey).where(ApiKey.prefix == prefix))
        ).one_or_none()

    async def list_all(self) -> Sequence[ApiKey]:
        """Load all keys, by owner and age."""
        query = select(ApiKey).order_by(ApiKey.owner, ApiKey.created_at)

        return (await self._session.scalars(query)).all()

    async def load_permissions(self, keys: Sequence[ApiKey]) -> dict[ApiKey, dict[str, bool]]:
        """Return, for each key, its projects and whether it may write to them."""
        query = (
            select(ApiKeyPermission)
            .where(ApiKeyPermission.api_key_id.in_([key.id for key in keys]))
            .order_by(ApiKeyPermission.project_id)
        )
        by_id = {key.id: key for key in keys}
        permissions: dict[ApiKey, dict[str, bool]] = {key: {} for key in keys}

        for row in await self._session.scalars(query):
            permissions[by_id[row.api_key_id]][row.project_id] = row.can_write

        return permissions

    async def touch(self, key: ApiKey, used_at: datetime) -> None:
        """Record when the key was used."""
        await self._session.execute(
            update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=used_at)
        )
