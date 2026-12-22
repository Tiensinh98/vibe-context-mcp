"""Local text embeddings with FastEmbed (ONNX on the CPU)."""

import asyncio
from collections.abc import Sequence

from fastembed import TextEmbedding

from app.core.config import Settings

_QUERY_PREFIXES = {
    "BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: ",
}
"""Instructions some models expect in front of a query. FastEmbed does not add them."""


class FastEmbedEmbedder:
    """Implements the `TextEmbedder` port. No text leaves the process."""

    def __init__(self, settings: Settings) -> None:
        """Prepare the adapter without any I/O. Call `load` before embedding."""
        self._settings = settings
        self._model: TextEmbedding | None = None
        self._query_prefix = _QUERY_PREFIXES.get(settings.EMBEDDING_MODEL, "")

    async def load(self) -> None:
        """Load the model, downloading it on first use."""
        self._model = await asyncio.to_thread(
            TextEmbedding,
            self._settings.EMBEDDING_MODEL,
            cache_dir=self._settings.EMBEDDING_CACHE_DIR,
            threads=self._settings.EMBEDDING_THREADS,
        )

    @property
    def model_name(self) -> str:
        """Name of the model."""
        return self._settings.EMBEDDING_MODEL

    @property
    def dimension(self) -> int:
        """Length of the vectors."""
        return TextEmbedding.get_embedding_size(self._settings.EMBEDDING_MODEL)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts that will be stored."""
        return await asyncio.to_thread(self._embed, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
        return (await asyncio.to_thread(self._embed, [self._query_prefix + text]))[0]

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            raise RuntimeError("Call load() before embedding")

        return [vector.tolist() for vector in self._model.embed(texts)]
