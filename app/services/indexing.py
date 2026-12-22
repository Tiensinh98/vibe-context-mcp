"""Keep the search index in step with Postgres."""

import asyncio
import hashlib
import logging
import uuid
from datetime import timedelta
from itertools import batched

from app.core.constants import (
    CHUNK_MAX_CHARS,
    INDEX_BATCH_SIZE,
    INDEX_ERROR_MAX_CHARS,
    INDEX_LEASE_SECONDS,
    INDEX_RETRY_BASE_SECONDS,
    INDEX_RETRY_MAX_SECONDS,
    INDEX_TIMEOUT_SECONDS,
)
from app.db.repositories.documents import StoredDocument
from app.db.uow import UnitOfWorkFactory
from app.models import Branch, DocType, DocumentSection
from app.schemas.search import ChunkPayload, IndexedChunk
from app.services.ports import SearchIndex, TextEmbedder
from app.utils.markdown import split_chunks

logger = logging.getLogger(__name__)


class IndexingService:
    """Works through the queue of changed documents."""

    def __init__(
        self, uow_factory: UnitOfWorkFactory, embedder: TextEmbedder, index: SearchIndex
    ) -> None:
        """Create the service.

        Args:
            uow_factory: From `app.db.uow.unit_of_work_factory`.
            embedder: Computes the vectors.
            index: Stores the chunks.
        """
        self._uow_factory = uow_factory
        self._embedder = embedder
        self._index = index
        self._index_ready = False

    async def run_next(self) -> bool:
        """Index the next due document. A failure is logged and retried later.

        Returns:
            Whether there was a job.

        Raises:
            SearchUnavailableError: If the index cannot be prepared. No job is taken then.
        """
        if not self._index_ready:
            await self._index.ensure_ready()
            self._index_ready = True

        async with self._uow_factory() as uow:
            job = await uow.index_jobs.claim_next(timedelta(seconds=INDEX_LEASE_SECONDS))
            await uow.commit()

        if job is None:
            return False

        try:
            async with asyncio.timeout(INDEX_TIMEOUT_SECONDS):
                revision = await self._index_document(job.document_id)
        except Exception as error:
            # One bad document or an outage must not stop the queue.
            logger.exception("Indexing document %s failed", job.document_id)
            await self._retry_later(job.document_id, job.attempts, error)
            return True

        async with self._uow_factory() as uow:
            await uow.index_jobs.complete(job.document_id, revision)
            await uow.commit()

        return True

    async def reindex_all(self) -> None:
        """Queue all documents, for example after changing the embedding model."""
        async with self._uow_factory() as uow:
            await uow.index_jobs.enqueue_all()
            await uow.commit()

    async def _index_document(self, document_id: uuid.UUID) -> int:
        """Store the changed chunks, then remove the outdated ones. Return the indexed revision."""
        async with self._uow_factory() as uow:
            loaded = await uow.documents.get_with_sections(document_id)

        if loaded is None:
            return 0

        document, branch = loaded
        wanted = self._build_payloads(document, branch)
        stored = await self._index.get_fingerprints(document_id)
        changed = [key for key, item in wanted.items() if stored.get(key) != item.fingerprint]

        for batch in batched(changed, INDEX_BATCH_SIZE):
            texts = [_search_text(wanted[key]) for key in batch]
            vectors = await self._embedder.embed_documents(texts)
            await self._index.upsert(
                [
                    IndexedChunk(id=key, vector=vector, search_text=text, payload=wanted[key])
                    for key, vector, text in zip(batch, vectors, texts, strict=True)
                ]
            )

        if outdated := stored.keys() - wanted.keys():
            await self._index.delete(outdated)

        logger.info(
            "Indexed document %s: %d chunks, %d changed, %d removed",
            document_id,
            len(wanted),
            len(changed),
            len(outdated),
        )

        return document.row.revision

    def _build_payloads(
        self, document: StoredDocument, branch: Branch
    ) -> dict[uuid.UUID, ChunkPayload]:
        payloads: dict[uuid.UUID, ChunkPayload] = {}

        for section in document.sections:
            for number, payload in enumerate(self._section_payloads(section, document, branch)):
                chunk_id = uuid.uuid5(document.row.id, f"{section.key}\n{number}")
                payloads[chunk_id] = payload

        return payloads

    def _section_payloads(
        self, section: DocumentSection, document: StoredDocument, branch: Branch
    ) -> list[ChunkPayload]:
        payloads: list[ChunkPayload] = []

        for chunk in split_chunks(section.text or "", CHUNK_MAX_CHARS):
            path = " > ".join(part for part in (section.key, chunk.heading) if part)
            # The revision is included because search drops chunks of an older section revision.
            identity = f"{self._embedder.model_name}\n{section.revision}\n{path}\n{chunk.text}"
            payloads.append(
                ChunkPayload(
                    project_id=branch.project_id,
                    branch=branch.name,
                    document_id=document.row.id,
                    doc_type=DocType(document.row.doc_type),
                    section=section.key,
                    section_path=path,
                    revision=section.revision,
                    author=section.author,
                    commit=section.commit,
                    updated_at=section.updated_at,
                    text=chunk.text,
                    fingerprint=hashlib.sha256(identity.encode()).hexdigest(),
                )
            )

        return payloads

    async def _retry_later(self, document_id: uuid.UUID, attempts: int, error: Exception) -> None:
        delay = min(INDEX_RETRY_BASE_SECONDS * 2 ** min(attempts, 10), INDEX_RETRY_MAX_SECONDS)

        async with self._uow_factory() as uow:
            await uow.index_jobs.retry_later(
                document_id,
                delay=timedelta(seconds=delay),
                error=f"{type(error).__name__}: {error}"[:INDEX_ERROR_MAX_CHARS],
            )
            await uow.commit()


def _search_text(payload: ChunkPayload) -> str:
    """The text that is embedded and searched: the headings give a chunk its context."""
    return f"{payload.section_path}\n{payload.text}"
