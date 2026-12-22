"""Queries on projects and branches."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.base import SqlAlchemyRepository
from app.models import Branch, Project


class ProjectRepository(SqlAlchemyRepository[Project]):
    """Registered projects."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, Project)

    async def get_for_update(self, project_id: str) -> Project | None:
        """Load a project and lock its row until the transaction ends."""
        return await self._session.get(Project, project_id, with_for_update=True)

    async def list_all(self) -> Sequence[Project]:
        """Load all projects by ID."""
        return (await self._session.scalars(select(Project).order_by(Project.id))).all()


class BranchRepository(SqlAlchemyRepository[Branch]):
    """Branches that have memory."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, Branch)

    async def list_for_project(self, project_id: str) -> Sequence[Branch]:
        """Load all branches of a project by name."""
        query = select(Branch).where(Branch.project_id == project_id).order_by(Branch.name)

        return (await self._session.scalars(query)).all()

    async def add_if_missing(
        self, *, project_id: str, name: str, parent_id: uuid.UUID, created_by: str
    ) -> None:
        """Create a branch, unless a parallel request already did."""
        await self._session.execute(
            insert(Branch)
            .values(project_id=project_id, name=name, parent_id=parent_id, created_by=created_by)
            .on_conflict_do_nothing(index_elements=[Branch.project_id, Branch.name])
        )
