"""Local text embeddings with FastEmbed (ONNX on the CPU)."""

import asyncio
from collections.abc import Sequence
from typing import Self

from fastembed import TextEmbedding

from app.core.config import Settings

_QUERY_PREFIXES = {
    "BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: ",
}
"""Instructions some models expect in front of a query. FastEmbed does not add them."""


class FastEmbedEmbedder:
    """Implements the `TextEmbedder` port. No text leaves the process."""

    def __init__(self, model: TextEmbedding, model_name: str) -> None:
        """Wrap a loaded model. Use `load` to create one from the settings."""
        self._model = model
        self._model_name = model_name
        self._query_prefix = _QUERY_PREFIXES.get(model_name, "")

    @classmethod
    async def load(cls, settings: Settings) -> Self:
        """Load the model, downloading it on first use."""
        model = await asyncio.to_thread(
            TextEmbedding,
            settings.EMBEDDING_MODEL,
            cache_dir=settings.EMBEDDING_CACHE_DIR,
            threads=settings.EMBEDDING_THREADS,
        )

        return cls(model, settings.EMBEDDING_MODEL)

    @property
    def model_name(self) -> str:
        """Name of the model."""
        return self._model_name

    @property
    def dimension(self) -> int:
        """Length of the vectors."""
        return self._model.embedding_size

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts that will be stored."""
        return await asyncio.to_thread(self._embed, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query."""
        return (await asyncio.to_thread(self._embed, [self._query_prefix + text]))[0]

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)]
