"""Generic repository."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base


class SqlAlchemyRepository[M: Base]:
    """Basic persistence for one model type."""

    def __init__(self, session: AsyncSession, model: type[M]) -> None:
        """Bind the repository to the unit of work's session.

        Args:
            session: The active session.
            model: The ORM class this repository manages.
        """
        self._session = session
        self._model = model

    def add(self, entity: M) -> M:
        """Stage an entity for insert."""
        self._session.add(entity)

        return entity

    async def get(self, entity_id: Any) -> M | None:  # noqa: ANN401 - key type varies per model
        """Load an entity by primary key."""
        return await self._session.get(self._model, entity_id)
