import asyncio
import uuid
from collections.abc import Sequence
from datetime import timedelta

import pytest
from qdrant_client import AsyncQdrantClient
from sqlalchemy import func, select, update

from app.core.errors import ProjectNotFoundError, SearchUnavailableError
from app.db.uow import UnitOfWorkFactory
from app.integrations.qdrant_index import QdrantSearchIndex
from app.models import DocType, IndexJob
from app.schemas.projects import ProjectCreate
from app.schemas.search import SearchRequest
from app.services.indexing import IndexingService
from app.services.memory import MemoryService
from app.services.projects import ProjectService
from app.services.search import SearchService
from tests.fakes import DIMENSION, FakeEmbedder
from tests.integration.helpers import CONTEXT, LESSONS, PATTERNS, on


async def drain(indexing: IndexingService) -> None:
    while await indexing.run_next():
        pass


async def find(
    search: SearchService,
    query: str,
    branch: str = "dev",
    project: str = "mgl-be",
    doc_types: list[DocType] | None = None,
) -> list[tuple[str, str]]:
    """Return `(source branch, excerpt)` of each hit."""
    result = await search.search(
        SearchRequest(project_id=project, branch=branch, query=query, doc_types=doc_types)
    )
    return [(hit.source_branch, hit.excerpt) for hit in result.hits]


async def make_all_jobs_due(uow_factory: UnitOfWorkFactory) -> None:
    async with uow_factory() as uow:
        await uow.session.execute(update(IndexJob).values(available_at=func.now()))
        await uow.commit()


# What a branch can find


async def test_projects_never_see_each_other(
    projects: ProjectService,
    memory: MemoryService,
    indexing: IndexingService,
    search: SearchService,
) -> None:
    await projects.register(ProjectCreate(project_id="other", default_branch="dev"), author="lan")
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha mgl", author="minh")
    await memory.replace_document(
        on("dev", project="other"), CONTEXT, "## Focus\n\nalpha other", author="lan"
    )
    await drain(indexing)

    assert await find(search, "alpha") == [("dev", "alpha mgl")]
    assert await find(search, "alpha", project="other") == [("dev", "alpha other")]
    with pytest.raises(ProjectNotFoundError):
        await find(search, "alpha", project="missing")


async def test_branch_finds_its_context_and_shared_lessons_only(
    memory: MemoryService, indexing: IndexingService, search: SearchService
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha dev", author="minh")
    await memory.replace_document(on("a"), CONTEXT, "## Focus\n\nalpha a", author="minh")
    await memory.replace_document(on("b"), CONTEXT, "## Focus\n\nalpha b", author="minh")
    await memory.replace_document(on("dev"), LESSONS, "## L1\n\nalpha lesson", author="minh")
    await drain(indexing)

    assert set(await find(search, "alpha", "a")) == {("a", "alpha a"), ("dev", "alpha lesson")}
    assert set(await find(search, "alpha", "new")) == {
        ("dev", "alpha dev"),
        ("dev", "alpha lesson"),
    }
    assert await find(search, "alpha", "a", doc_types=[LESSONS]) == [("dev", "alpha lesson")]


async def test_archives_are_searched_only_on_request(
    memory: MemoryService, indexing: IndexingService, search: SearchService
) -> None:
    await memory.replace_document(on("dev"), DocType.HISTORY, "## Old\n\nalpha", author="minh")
    await drain(indexing)

    assert await find(search, "alpha") == []
    assert await find(search, "alpha", doc_types=[DocType.HISTORY]) == [("dev", "alpha")]


async def test_overridden_and_hidden_sections_are_not_found(
    memory: MemoryService, indexing: IndexingService, search: SearchService
) -> None:
    await memory.replace_document(
        on("dev"),
        PATTERNS,
        "## Auth\n\nalpha dev\n\n## Data\n\nalpha data\n\n## Old\n\nalpha old",
        author="minh",
    )
    await memory.update_section(on("x"), PATTERNS, "Auth", "alpha x", author="minh")
    await memory.delete_section(on("x", 1), PATTERNS, "Old", author="minh")
    await drain(indexing)

    assert set(await find(search, "alpha", "x")) == {("x", "alpha x"), ("dev", "alpha data")}
    assert len(await find(search, "alpha", "dev")) == 3


async def test_many_overridden_sections_do_not_push_out_the_answer(
    memory: MemoryService, indexing: IndexingService, search: SearchService
) -> None:
    old = "\n\n".join(f"## S{i}\n\nalpha alpha alpha" for i in range(60))
    new = "\n\n".join(f"## S{i}\n\nunrelated {i}" for i in range(60))
    await memory.replace_document(on("dev"), PATTERNS, f"{old}\n\n## Z\n\nalpha z", author="minh")
    await memory.replace_document(on("x"), PATTERNS, f"{new}\n\n## Z\n\nalpha z", author="minh")
    await drain(indexing)

    assert ("dev", "alpha z") in await find(search, "alpha", "x")


async def test_exact_identifier_is_found_by_bm25(
    memory: MemoryService, index: QdrantSearchIndex, uow_factory: UnitOfWorkFactory
) -> None:
    class BlindEmbedder(FakeEmbedder):
        """Gives every text the same vector, so that only BM25 can find anything."""

        async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            return [[1.0] * DIMENSION for _ in texts]

        async def embed_query(self, text: str) -> list[float]:
            return [1.0] * DIMENSION

    sections = "\n\n".join(f"## S{i}\n\nmigration mgl2026{i:04}" for i in range(50))
    await memory.replace_document(on("dev"), CONTEXT, sections, author="minh")
    await drain(IndexingService(uow_factory, BlindEmbedder(), index))

    hits = await find(SearchService(uow_factory, BlindEmbedder(), index), "mgl20260042")

    # The blind dense search also gives some section the first rank, so the two may tie.
    assert ("dev", "migration mgl20260042") in hits[:2]


# Keeping the index up to date


async def test_not_yet_indexed_changes_never_show_old_text(
    memory: MemoryService, indexing: IndexingService, search: SearchService
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha old", author="minh")
    await drain(indexing)
    await memory.update_section(on("dev", 1), CONTEXT, "Focus", "alpha new", author="minh")

    result = await search.search(SearchRequest(project_id="mgl-be", branch="dev", query="alpha"))
    assert (result.hits, result.not_indexed_yet) == ([], [CONTEXT])

    await drain(indexing)
    result = await search.search(SearchRequest(project_id="mgl-be", branch="dev", query="alpha"))
    assert [hit.excerpt for hit in result.hits] == ["alpha new"]
    assert result.not_indexed_yet == []


async def test_only_changed_sections_are_embedded_again(
    memory: MemoryService,
    indexing: IndexingService,
    embedder: FakeEmbedder,
    index: QdrantSearchIndex,
    uow_factory: UnitOfWorkFactory,
) -> None:
    await memory.replace_document(on("dev"), LESSONS, "## A\n\na\n\n## B\n\nb", author="minh")
    await drain(indexing)
    embedder.embedded.clear()

    await memory.replace_document(on("dev", 1), LESSONS, "## B\n\nb2\n\n## C\n\nc", author="minh")
    await drain(indexing)

    assert embedder.embedded == ["B\nb2", "C\nc"]
    async with uow_factory() as uow:
        dev = (await uow.branches.list_for_project("mgl-be"))[0]
        document = (await uow.documents.load_for_branches([dev.id], LESSONS))[dev.id]
    assert len(await index.get_fingerprints(document.row.id)) == 2


async def test_outage_keeps_the_job_and_indexes_later(
    memory: MemoryService,
    indexing: IndexingService,
    search: SearchService,
    embedder: FakeEmbedder,
    uow_factory: UnitOfWorkFactory,
) -> None:
    class ReadyIndex(QdrantSearchIndex):
        """Fails after it was prepared, as in an outage while the server runs."""

        async def ensure_ready(self) -> None:
            pass

    client = AsyncQdrantClient(url="http://127.0.0.1:1", check_compatibility=False)
    broken = ReadyIndex(client, collection_prefix="x", model_name="fake", dimension=DIMENSION)
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha", author="minh")

    assert await IndexingService(uow_factory, embedder, broken).run_next() is True
    with pytest.raises(SearchUnavailableError):
        await find(SearchService(uow_factory, embedder, broken), "alpha")
    await client.close()

    assert await indexing.run_next() is False, "the retry must wait"
    async with uow_factory() as uow:
        job = (await uow.session.scalars(select(IndexJob))).one()
    assert job.attempts == 1
    assert (job.last_error or "").startswith("SearchUnavailableError")

    await make_all_jobs_due(uow_factory)
    await drain(indexing)
    assert await find(search, "alpha") == [("dev", "alpha")]


async def test_no_job_is_taken_while_the_index_cannot_be_prepared(
    memory: MemoryService, embedder: FakeEmbedder, uow_factory: UnitOfWorkFactory
) -> None:
    client = AsyncQdrantClient(url="http://127.0.0.1:1", check_compatibility=False)
    broken = QdrantSearchIndex(
        client, collection_prefix="x", model_name="fake", dimension=DIMENSION
    )
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha", author="minh")

    with pytest.raises(SearchUnavailableError):
        await IndexingService(uow_factory, embedder, broken).run_next()
    await client.close()

    async with uow_factory() as uow:
        assert (await uow.session.scalars(select(IndexJob.attempts))).one() == 0


async def test_change_during_indexing_is_indexed_afterwards(
    memory: MemoryService,
    index: QdrantSearchIndex,
    search: SearchService,
    uow_factory: UnitOfWorkFactory,
) -> None:
    started, release = asyncio.Event(), asyncio.Event()

    class SlowEmbedder(FakeEmbedder):
        async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            started.set()
            await release.wait()
            return await super().embed_documents(texts)

    slow = IndexingService(uow_factory, SlowEmbedder(), index)
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha one", author="minh")
    first = asyncio.create_task(slow.run_next())
    await started.wait()
    await memory.update_section(on("dev", 1), CONTEXT, "Focus", "alpha two", author="minh")

    async with asyncio.timeout(5):
        assert await slow.run_next() is False, "a second worker must not take the same document"

    release.set()
    await first
    await drain(slow)
    assert await find(search, "alpha") == [("dev", "alpha two")]


async def test_parallel_workers_claim_different_jobs(
    memory: MemoryService, uow_factory: UnitOfWorkFactory
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## A\n\na", author="minh")
    await memory.replace_document(on("dev"), LESSONS, "## A\n\na", author="minh")
    lease = timedelta(minutes=1)

    async with uow_factory() as first, uow_factory() as second:
        one = await first.index_jobs.claim_next(lease)
        two = await second.index_jobs.claim_next(lease)
        assert one is not None
        assert two is not None
        assert one.document_id != two.document_id


async def test_reindex_all_fills_a_new_index(
    memory: MemoryService,
    indexing: IndexingService,
    search: SearchService,
    index: QdrantSearchIndex,
    embedder: FakeEmbedder,
) -> None:
    await memory.replace_document(on("dev"), CONTEXT, "## Focus\n\nalpha", author="minh")
    await drain(indexing)
    await index.delete(await _all_chunk_ids(index))
    assert await find(search, "alpha") == []

    await indexing.reindex_all()
    await drain(indexing)

    assert await find(search, "alpha") == [("dev", "alpha")]


async def _all_chunk_ids(index: QdrantSearchIndex) -> list[uuid.UUID]:
    points, _ = await index._client.scroll(index.collection, limit=100)
    return [uuid.UUID(str(point.id)) for point in points]


async def test_index_setup_can_run_twice(index: QdrantSearchIndex) -> None:
    await index.ensure_ready()
