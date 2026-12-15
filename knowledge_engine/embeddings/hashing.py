"""Feature-hashing embedder: a deterministic bag of words and word pairs. **Lexical, not semantic**, no dependency."""

from __future__ import annotations

import hashlib
import math
import re

_TOKEN = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


class HashingEmbedder:
    """Words and adjacent word pairs hashed into ``dimension`` signed buckets, L2 normalized."""

    def __init__(self, dimension: int = 512) -> None:
        self.dimension = dimension
        self.id = f"hashing-{dimension}-v1"

    def _vector(self, text: str) -> list[float]:
        words = [_stem(w) for w in _TOKEN.findall(text.lower())]
        features = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        vec = [0.0] * self.dimension
        for f in features:
            digest = hashlib.blake2b(f.encode(), digest_size=8).digest()
            n = int.from_bytes(digest, "big")
            vec[n % self.dimension] += 1.0 if (n >> 63) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]
