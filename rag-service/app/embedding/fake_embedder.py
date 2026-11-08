"""Embedder giả, tất định (cùng text → cùng vector). Dùng cho test."""

from __future__ import annotations

import hashlib
import math


class FakeEmbedder:
    def __init__(self, dims: int = 1536, model_name: str = "fake-embedding") -> None:
        self.dims = dims
        self.model_name = model_name
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        raw: list[float] = []
        counter = 0
        while len(raw) < self.dims:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            raw.extend((byte - 127.5) / 127.5 for byte in digest)
            counter += 1
        raw = raw[: self.dims]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]
