from __future__ import annotations

from typing import Protocol


class Embedder(Protocol):
    model_name: str
    dims: int

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Trả về 1 vector cho mỗi text, đúng thứ tự đầu vào."""
        ...
