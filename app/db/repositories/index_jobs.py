"""Queue of documents waiting to be indexed. There is at most one job per document."""

import uuid
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.base import SqlAlchemyRepository
from app.models import DocType, Document, IndexJob


class IndexJobRepository(SqlAlchemyRepository[IndexJob]):
    """Jobs become due at `available_at`. Claiming one moves that time to the end of the lease."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, IndexJob)

    async def enqueue(self, document_id: uuid.UUID, revision: int) -> None:
        """Queue a document, or point its existing job at the new revision.

        An existing job keeps its `available_at`: a worker may be indexing the document right now,
        and a second worker must not start before that one finishes.
        """
        await self._session.execute(
            insert(IndexJob)
            .values(document_id=document_id, revision=revision, attempts=0)
            .on_conflict_do_update(
                index_elements=[IndexJob.document_id], set_={"revision": revision}
            )
        )

    async def enqueue_all(self) -> None:
        """Queue every written document, for example after changing the embedding model."""
        documents = select(Document.id, Document.revision, literal(0)).where(Document.revision > 0)

        await self._session.execute(
            insert(IndexJob)
            .from_select(["document_id", "revision", "attempts"], documents)
            .on_conflict_do_nothing(index_elements=[IndexJob.document_id])
        )

    async def claim_next(self, lease: timedelta) -> IndexJob | None:
        """Take the oldest due job for the length of the lease. Commit to keep it."""
        query = (
            select(IndexJob)
            .where(IndexJob.available_at <= func.now())
            .order_by(IndexJob.available_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = (await self._session.scalars(query)).one_or_none()

        if job is not None:
            job.attempts += 1
            job.available_at = func.now() + lease

        return job

    async def complete(self, document_id: uuid.UUID, indexed_revision: int) -> None:
        """Remove the job, or make it due again if the document changed in the meantime."""
        await self._session.execute(
            delete(IndexJob).where(
                IndexJob.document_id == document_id, IndexJob.revision <= indexed_revision
            )
        )
        await self._session.execute(
            update(IndexJob)
            .where(IndexJob.document_id == document_id)
            .values(available_at=func.now(), attempts=0, last_error=None)
        )

    async def retry_later(self, document_id: uuid.UUID, *, delay: timedelta, error: str) -> None:
        """Release a failed job and make it due again after `delay`."""
        await self._session.execute(
            update(IndexJob)
            .where(IndexJob.document_id == document_id)
            .values(available_at=func.now() + delay, last_error=error)
        )

    async def list_pending(self, branch_ids: Sequence[uuid.UUID]) -> set[tuple[uuid.UUID, DocType]]:
        """Return which documents of some branches are not fully indexed yet."""
        query = (
            select(Document.branch_id, Document.doc_type)
            .join(IndexJob, IndexJob.document_id == Document.id)
            .where(Document.branch_id.in_(branch_ids))
        )

        return {
            (branch_id, DocType(doc_type))
            for branch_id, doc_type in await self._session.execute(query)
        }
