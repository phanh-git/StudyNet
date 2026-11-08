"""Adapter cho các API tương thích OpenAI (DeepSeek, ...) + map lỗi SDK openai."""

from __future__ import annotations

import asyncio

import openai
from openai import AsyncOpenAI

from app.llm.base import ChatMessage, FinishReason, GenerationParams, LLMResult
from app.llm.errors import (
    ProviderConnectionError,
    ProviderEmptyOutputError,
    ProviderError,
    ProviderSafetyBlockedError,
    ProviderTimeoutError,
    error_from_status,
    parse_retry_after,
)

_FINISH_MAP: dict[str, FinishReason] = {
    "stop": "stop",
    "length": "length",
    "content_filter": "safety",
}


def map_openai_error(error: Exception, provider: str) -> ProviderError:
    # APITimeoutError là lớp con của APIConnectionError → phải kiểm tra trước.
    if isinstance(error, openai.APITimeoutError):
        return ProviderTimeoutError(str(error), provider=provider)
    if isinstance(error, openai.APIConnectionError):
        return ProviderConnectionError(str(error), provider=provider)
    if isinstance(error, openai.APIStatusError):
        retry_after = parse_retry_after(error.response.headers.get("retry-after"))
        return error_from_status(error.status_code, str(error), provider=provider, retry_after_s=retry_after)
    return ProviderError(str(error), provider=provider)


class OpenAICompatibleClient:
    def __init__(self, *, provider: str, api_key: str, model: str, base_url: str | None = None) -> None:
        self.provider = provider
        self.model = model
        # max_retries=0: tắt retry ngầm của SDK – retry do app/llm/retry.py quản lý.
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0)

    async def generate(self, messages: list[ChatMessage], params: GenerationParams) -> LLMResult:
        kwargs: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": params.temperature,
            "max_tokens": params.max_output_tokens,
        }
        if params.json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = await asyncio.wait_for(
                self._client.chat.completions.create(**kwargs), timeout=params.timeout_s
            )
        except TimeoutError as error:
            raise ProviderTimeoutError(f"quá {params.timeout_s}s", provider=self.provider) from error
        except openai.OpenAIError as error:
            raise map_openai_error(error, self.provider) from error

        if not response.choices:
            raise ProviderEmptyOutputError("không có choice nào", provider=self.provider)
        choice = response.choices[0]
        finish = _FINISH_MAP.get(choice.finish_reason or "", "other")
        text = (choice.message.content or "").strip()

        if finish == "safety":
            raise ProviderSafetyBlockedError("bị bộ lọc nội dung chặn", provider=self.provider)
        if not text:
            raise ProviderEmptyOutputError("output rỗng", provider=self.provider)

        usage = response.usage
        return LLMResult(
            text=text,
            finish_reason=finish,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            provider=self.provider,
            model=self.model,
        )
