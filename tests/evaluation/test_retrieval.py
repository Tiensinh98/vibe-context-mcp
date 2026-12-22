"""Search quality on the sample memory. Run with `make eval`."""

import json
import time
from pathlib import Path

import pytest
from pydantic import SecretStr
from qdrant_client import AsyncQdrantClient

from app.core.config import Settings
from app.db.uow import UnitOfWorkFactory
from app.integrations.fastembed_embedder import FastEmbedEmbedder
from app.integrations.qdrant_index import QdrantSearchIndex
from app.models import DocType
from app.schemas.search import SearchHit, SearchRequest
from app.services.indexing import IndexingService
from app.services.memory import MemoryService
from app.services.search import SearchService
from tests.conftest import ROOT
from tests.integration.helpers import on

QUESTIONS = ROOT / ".project" / "evaluation" / "questions.json"
SAMPLE = ROOT / ".project" / "memory-bank"
FILES = {
    DocType.LESSONS: "lessons-learned/index.md",
    DocType.LESSONS_META: "lessons-learned/meta-index.md",
    DocType.LESSONS_DETAILED: "lessons-learned/detailed.md",
    DocType.LESSONS_PENDING: "lessons-learned/pending.md",
}
TARGET = 0.9


def matches(hit: SearchHit, expected: list[str]) -> bool:
    found = f"{hit.doc_type}:{hit.section}".replace("lessonsDetailed:", "lessons:")
    return any(found.startswith(item) for item in expected)


@pytest.mark.evaluation
@pytest.mark.skipif(not QUESTIONS.exists(), reason="the private sample memory is not available")
async def test_right_section_is_in_the_top_five(
    memory: MemoryService, uow_factory: UnitOfWorkFactory, qdrant_url: str
) -> None:
    embedder = FastEmbedEmbedder(Settings(DATABASE_URL=SecretStr("unused")))
    await embedder.load()
    client = AsyncQdrantClient(url=qdrant_url)
    index = QdrantSearchIndex(
        client,
        collection_prefix="eval",
        model_name=embedder.model_name,
        dimension=embedder.dimension,
    )
    await index.ensure_ready()

    for doc_type in DocType:
        path: Path = SAMPLE / FILES.get(doc_type, f"{doc_type}.md")
        markdown = path.read_text(encoding="utf-8")  # noqa: ASYNC240 - a small local file
        await memory.replace_document(on("dev"), doc_type, markdown, author="eval")

    indexing = IndexingService(uow_factory, embedder, index)
    started = time.perf_counter()

    while await indexing.run_next():
        pass

    print(f"\nindexed in {time.perf_counter() - started:.0f} s")
    search = SearchService(uow_factory, embedder, index)

    for label, doc_types in (("with archives", list(DocType)), ("default", None)):
        ranks: list[int | None] = []
        sizes: list[int] = []

        for item in json.loads(QUESTIONS.read_text(encoding="utf-8")):
            result = await search.search(
                SearchRequest(
                    project_id="mgl-be", branch="feature/x", query=item["q"], doc_types=doc_types
                )
            )
            rank = next(
                (n for n, hit in enumerate(result.hits, 1) if matches(hit, item["expect"])), None
            )
            ranks.append(rank)
            sizes.append(sum(len(hit.excerpt) for hit in result.hits))

            if rank is None:
                found = [f"{hit.doc_type}:{hit.section[:40]}" for hit in result.hits]
                print(f"  miss: {item['q']} -> {found}")

        in_top = sum(rank is not None for rank in ranks) / len(ranks)
        first = sum(rank == 1 for rank in ranks) / len(ranks)
        print(f"{label}: top 5 {in_top:.0%}, first {first:.0%}, {sum(sizes) // len(sizes)} chars")

    await client.close()
    assert in_top >= TARGET
