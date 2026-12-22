"""Search index in Qdrant: one collection for all projects, with dense and BM25 vectors."""

import re
import uuid
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from http import HTTPStatus

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.common.client_exceptions import QdrantException
from qdrant_client.http.exceptions import ApiException, UnexpectedResponse

from app.core.config import Settings
from app.core.errors import SearchUnavailableError
from app.schemas.search import ChunkPayload, IndexedChunk, SearchSource

_DENSE = "dense"
_BM25 = "bm25"
_BM25_MODEL = "Qdrant/bm25"
_SCROLL_PAGE = 1000


def build_qdrant_client(settings: Settings) -> AsyncQdrantClient:
    """Create the client. The caller closes it on shutdown."""
    api_key = settings.QDRANT_API_KEY

    return AsyncQdrantClient(
        url=settings.QDRANT_URL,
        api_key=api_key.get_secret_value() if api_key else None,
        timeout=settings.QDRANT_TIMEOUT_SECONDS,
        check_compatibility=False,
    )


class QdrantSearchIndex:
    """Implements the `SearchIndex` port. BM25 vectors are computed by the Qdrant server."""

    def __init__(
        self, client: AsyncQdrantClient, *, collection_prefix: str, model_name: str, dimension: int
    ) -> None:
        """Create the index. Call `ensure_ready` before using it.

        Args:
            client: From `build_qdrant_client`.
            collection_prefix: Start of the collection name.
            model_name: The embedding model. Each model gets its own collection.
            dimension: Length of the dense vectors.
        """
        model_slug = re.sub(r"[^a-z0-9]+", "-", model_name.lower()).strip("-")
        self._client = client
        self._dimension = dimension
        self.collection = f"{collection_prefix}-{model_slug}"

    async def ensure_ready(self) -> None:
        """Create the collection and its payload indexes if they are missing."""
        with _translate_errors():
            if not await self._client.collection_exists(self.collection):
                await self._create_collection()

            await self._client.create_payload_index(
                self.collection,
                "project_id",
                models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True),
            )

            for name in ("branch", "doc_type", "document_id"):
                await self._client.create_payload_index(
                    self.collection, name, models.PayloadSchemaType.KEYWORD
                )

    async def get_fingerprints(self, document_id: uuid.UUID) -> dict[uuid.UUID, str]:
        """Return the fingerprint of each stored chunk of a document."""
        fingerprints: dict[uuid.UUID, str] = {}
        offset: models.ExtendedPointId | None = None

        with _translate_errors():
            while True:
                points, offset = await self._client.scroll(
                    self.collection,
                    scroll_filter=models.Filter(must=[_equals("document_id", str(document_id))]),
                    with_payload=["fingerprint"],
                    limit=_SCROLL_PAGE,
                    offset=offset,
                )
                fingerprints.update(
                    {uuid.UUID(str(p.id)): (p.payload or {}).get("fingerprint", "") for p in points}
                )

                if offset is None:
                    return fingerprints

    async def upsert(self, chunks: Sequence[IndexedChunk]) -> None:
        """Store chunks, replacing those with the same ID."""
        points = [
            models.PointStruct(
                id=str(chunk.id),
                vector={
                    _DENSE: chunk.vector,
                    _BM25: models.Document(text=chunk.search_text, model=_BM25_MODEL),
                },
                payload=chunk.payload.model_dump(mode="json"),
            )
            for chunk in chunks
        ]

        with _translate_errors():
            await self._client.upsert(self.collection, points, wait=True)

    async def delete(self, chunk_ids: Collection[uuid.UUID]) -> None:
        """Remove chunks."""
        with _translate_errors():
            await self._client.delete(
                self.collection, models.PointIdsList(points=[str(item) for item in chunk_ids])
            )

    async def search(
        self,
        project_id: str,
        sources: Sequence[SearchSource],
        *,
        text: str,
        vector: Sequence[float],
        limit: int,
    ) -> list[ChunkPayload]:
        """Combine dense and BM25 results. Both always filter by project and branch."""
        visible = models.Filter(
            must=[_equals("project_id", project_id)],
            should=[_source_filter(source) for source in sources],
        )

        with _translate_errors():
            response = await self._client.query_points(
                self.collection,
                prefetch=[
                    models.Prefetch(query=list(vector), using=_DENSE, filter=visible, limit=limit),
                    models.Prefetch(
                        query=models.Document(text=text, model=_BM25_MODEL),
                        using=_BM25,
                        filter=visible,
                        limit=limit,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=limit,
                with_payload=True,
            )

        return [ChunkPayload.model_validate(point.payload) for point in response.points]

    async def _create_collection(self) -> None:
        try:
            await self._client.create_collection(
                self.collection,
                vectors_config={
                    _DENSE: models.VectorParams(
                        size=self._dimension, distance=models.Distance.COSINE
                    )
                },
                sparse_vectors_config={
                    _BM25: models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )
        except UnexpectedResponse as error:
            # Another process created it between the check and this call.
            if error.status_code != HTTPStatus.CONFLICT:
                raise


def _equals(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _source_filter(source: SearchSource) -> models.Filter:
    excluded = models.FieldCondition(
        key="section", match=models.MatchAny(any=source.excluded_sections)
    )

    return models.Filter(
        must=[_equals("branch", source.branch), _equals("doc_type", source.doc_type)],
        must_not=[excluded] if source.excluded_sections else None,
    )


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except (ApiException, QdrantException) as error:
        raise SearchUnavailableError(
            "The search index is not available. Use exact reads and try the search again later."
        ) from error
