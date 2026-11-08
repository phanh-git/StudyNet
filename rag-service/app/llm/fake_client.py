"""LLM giả cho unit test / CI – không gọi mạng, không tốn tiền."""

from __future__ import annotations

from collections.abc import Iterable

from app.llm.base import ChatMessage, GenerationParams, LLMResult


class FakeLLMClient:
    def __init__(self, script: Iterable[str | Exception], *, provider: str = "fake", model: str = "fake-1") -> None:
        self.provider = provider
        self.model = model
        self._script = list(script)
        self.calls: list[tuple[list[ChatMessage], GenerationParams]] = []

    async def generate(self, messages: list[ChatMessage], params: GenerationParams) -> LLMResult:
        self.calls.append((messages, params))
        if not self._script:
            raise AssertionError("FakeLLMClient: hết kịch bản trả lời")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResult(text=item, finish_reason="stop", provider=self.provider, model=self.model)
