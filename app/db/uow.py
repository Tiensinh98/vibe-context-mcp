"""Unit of work: one session and one transaction per use case.

Usage:
    async with uow_factory() as uow:
        project = await uow.projects.get("mgl-be")
        ...
        await uow.commit()

Nothing is committed implicitly: leaving the block without `commit()` rolls back.
"""

from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.repositories.api_keys import ApiKeyRepository
from app.db.repositories.documents import (
    DocumentRepository,
    RevisionRepository,
)
from app.db.repositories.index_jobs import IndexJobRepository
from app.db.repositories.projects import BranchRepository, ProjectRepository


class UnitOfWork:
    """Owns one session for the duration of an `async with` block."""

    projects: ProjectRepository
    branches: BranchRepository
    documents: DocumentRepository
    revisions: RevisionRepository
    index_jobs: IndexJobRepository
    api_keys: ApiKeyRepository

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        """Create an unstarted unit of work.

        Args:
            session_factory: From `app.db.engine.build_session_factory`.
        """
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> Self:
        """Open the session and bind the repositories to it."""
        session = self._session_factory()
        self._session = session
        self.projects = ProjectRepository(session)
        self.branches = BranchRepository(session)
        self.documents = DocumentRepository(session)
        self.revisions = RevisionRepository(session)
        self.index_jobs = IndexJobRepository(session)
        self.api_keys = ApiKeyRepository(session)

        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the session, which rolls back uncommitted work.

        `close()` instead of `rollback()`: a rollback would also expire entities that were read.
        """
        try:
            await self.session.close()
        finally:
            self._session = None

    @property
    def session(self) -> AsyncSession:
        """The active session.

        Raises:
            RuntimeError: If used outside `async with`.
        """
        if self._session is None:
            raise RuntimeError("UnitOfWork used outside 'async with'")

        return self._session

    async def commit(self) -> None:
        """Commit the transaction."""
        await self.session.commit()

    async def flush(self) -> None:
        """Send pending changes to the database without committing."""
        await self.session.flush()


type UnitOfWorkFactory = Callable[[], UnitOfWork]


def unit_of_work_factory(session_factory: async_sessionmaker[AsyncSession]) -> UnitOfWorkFactory:
    """Return the zero-argument factory that services receive."""

    def create() -> UnitOfWork:
        return UnitOfWork(session_factory)

    return create
