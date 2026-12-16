"""A tiny deterministic embedder: hashed bag of words. For tests and offline smoke runs only."""

import hashlib
import math
import re
from collections.abc import Sequence

WORD = re.compile(r"\w+")


class HashingEmbedder:
    model_name = "hashing-256"
    dimension = 256

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for word in WORD.findall(text.lower()):
            digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
            vector[int.from_bytes(digest) % self.dimension] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]
