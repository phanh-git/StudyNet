"""Interface trung lập provider cho LLM (§10.1)."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel

Role = Literal["system", "user", "assistant"]
FinishReason = Literal["stop", "length", "safety", "other"]


class ChatMessage(BaseModel):
    role: Role
    content: str


class GenerationParams(BaseModel):
    temperature: float = 0.2
    max_output_tokens: int = 1024
    json_mode: bool = False
    timeout_s: float = 20.0


class LLMResult(BaseModel):
    text: str
    finish_reason: FinishReason
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider: str
    model: str
    attempts: int = 1


class LLMClient(Protocol):
    provider: str
    model: str

    async def generate(self, messages: list[ChatMessage], params: GenerationParams) -> LLMResult:
        """Gọi 1 lần (không retry). Phải ném `ProviderError` khi lỗi."""
        ...


def split_system(messages: list[ChatMessage]) -> tuple[str | None, list[ChatMessage]]:
    system_parts = [m.content for m in messages if m.role == "system"]
    rest = [m for m in messages if m.role != "system"]
    return ("\n\n".join(system_parts) if system_parts else None), rest
