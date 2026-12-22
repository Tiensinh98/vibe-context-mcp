"""Test doubles for the service ports."""

import hashlib
import re
from collections.abc import Sequence

DIMENSION = 128


class FakeEmbedder:
    """Bag-of-words vectors: texts that share words are similar. Records what was embedded."""

    model_name = "fake"
    dimension = DIMENSION

    def __init__(self) -> None:
        self.embedded: list[str] = []

    async def load(self) -> None:
        pass

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded += texts
        return [_vector(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return _vector(text)


def _vector(text: str) -> list[float]:
    vector = [0.01] * DIMENSION

    for word in re.findall(r"\w+", text.lower()):
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSION] += 1.0

    return vector
