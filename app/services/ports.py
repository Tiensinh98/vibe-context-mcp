"""External systems the services depend on, as types. Adapters live in `app.integrations`."""

import uuid
from collections.abc import Collection, Sequence
from typing import Protocol

from app.schemas.search import ChunkPayload, IndexedChunk, SearchSource


class TextEmbedder(Protocol):
    """Turns text into vectors."""

    @property
    def model_name(self) -> str:
        """Name of the model. Vectors of different models cannot be compared."""
        ...

    @property
    def dimension(self) -> int:
        """Length of the vectors."""
        ...

    async def load(self) -> None:
        """Prepare the model. Call it once before embedding anything."""
        ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts that will be stored."""
        ...

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
        ...


class SearchIndex(Protocol):
    """Stores chunks and finds the best matches.

    Every method raises `SearchUnavailableError` when the index cannot be reached.
    """

    async def ensure_ready(self) -> None:
        """Create the storage if it is missing. Safe to call again."""
        ...

    async def get_fingerprints(self, document_id: uuid.UUID) -> dict[uuid.UUID, str]:
        """Return the fingerprint of each stored chunk of a document."""
        ...

    async def upsert(self, chunks: Sequence[IndexedChunk]) -> None:
        """Store chunks, replacing those with the same ID."""
        ...

    async def delete(self, chunk_ids: Collection[uuid.UUID]) -> None:
        """Remove chunks."""
        ...

    async def search(
        self,
        project_id: str,
        sources: Sequence[SearchSource],
        *,
        text: str,
        vector: Sequence[float],
        limit: int,
    ) -> list[ChunkPayload]:
        """Return the best chunks of one project within `sources`, by meaning and by words."""
        ...
