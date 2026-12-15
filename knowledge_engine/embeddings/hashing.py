"""Feature-hashing embedder: a deterministic bag of words and word pairs. **Lexical, not semantic**, no dependency.

Counts are unsigned and damped (``1 + ln count``). A signed variant (v1) let two unrelated words that shared a bucket
cancel each other to zero, which the gold set exposed (ADR D-037); collisions now only add.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
import re

_TOKEN = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    return (
        word[:-1]
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss")
        else word
    )


class HashingEmbedder:
    """Words and adjacent word pairs hashed into ``dimension`` buckets, L2 normalized."""

    def __init__(self, dimension: int = 1024) -> None:
        self.dimension = dimension
        self.hint_floor = 0.2  # gold-set sweep (docs/plan/reports/F26_retrieval.md): a heuristic, not a guarantee
        self.id = f"hashing-{dimension}-v2"

    def _vector(self, text: str) -> list[float]:
        words = [_stem(w) for w in _TOKEN.findall(text.lower())]
        features = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        vec = [0.0] * self.dimension
        buckets = Counter(
            int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            % self.dimension
            for f in features
        )
        for bucket, count in buckets.items():
            vec[bucket] = 1.0 + math.log(count)
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]
