"""Adapter Gemini (SDK `google-genai`)."""

from __future__ import annotations

import asyncio
import re

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.llm.base import ChatMessage, FinishReason, GenerationParams, LLMResult, split_system
from app.llm.errors import (
    ProviderConnectionError,
    ProviderEmptyOutputError,
    ProviderSafetyBlockedError,
    ProviderTimeoutError,
    error_from_status,
)

_SAFETY_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}


_RETRY_DELAY = re.compile(r"""['"]retryDelay['"]\s*:\s*['"](\d+(?:\.\d+)?)s['"]""")


def retry_delay_from(error: Exception) -> float | None:
    """429 của Gemini kèm RetryInfo.retryDelay (vd '34s') → chờ đúng thời gian, hoặc bỏ retry nếu quá deadline."""
    match = _RETRY_DELAY.search(str(error))
    return float(match.group(1)) if match else None


def _map_finish(reason_name: str | None) -> FinishReason:
    if reason_name == "STOP":
        return "stop"
    if reason_name == "MAX_TOKENS":
        return "length"
    if reason_name in _SAFETY_REASONS:
        return "safety"
    return "other"


class GeminiClient:
    provider = "gemini"

    def __init__(self, *, api_key: str, model: str, thinking_budget: int | None = None) -> None:
        self.model = model
        self._thinking_budget = thinking_budget
        self._client = genai.Client(api_key=api_key)

    def _build_config(self, system: str | None, params: GenerationParams) -> types.GenerateContentConfig:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=params.temperature,
            max_output_tokens=params.max_output_tokens,
        )
        if params.json_mode:
            config.response_mime_type = "application/json"
        if self._thinking_budget is not None:
            config.thinking_config = types.ThinkingConfig(thinking_budget=self._thinking_budget)
        return config

    async def generate(self, messages: list[ChatMessage], params: GenerationParams) -> LLMResult:
        system, rest = split_system(messages)
        contents = [
            types.Content(role="model" if m.role == "assistant" else "user", parts=[types.Part(text=m.content)])
            for m in rest
        ]

        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self.model, contents=contents, config=self._build_config(system, params)
                ),
                timeout=params.timeout_s,
            )
        except TimeoutError as error:
            raise ProviderTimeoutError(f"quá {params.timeout_s}s", provider=self.provider) from error
        except genai_errors.APIError as error:
            raise error_from_status(error.code, str(error), provider=self.provider,
                                    retry_after_s=retry_delay_from(error)) from error
        except httpx.TransportError as error:
            raise ProviderConnectionError(str(error), provider=self.provider) from error

        candidates = response.candidates or []
        if not candidates:
            block = getattr(response.prompt_feedback, "block_reason", None)
            if block:
                raise ProviderSafetyBlockedError(f"prompt bị chặn: {block}", provider=self.provider)
            raise ProviderEmptyOutputError("không có candidate nào", provider=self.provider)

        reason = candidates[0].finish_reason
        finish = _map_finish(reason.name if reason is not None else None)
        text = (response.text or "").strip()

        if finish == "safety":
            raise ProviderSafetyBlockedError(f"finish_reason={reason}", provider=self.provider)
        if not text:
            raise ProviderEmptyOutputError(f"output rỗng (finish_reason={reason})", provider=self.provider)

        usage = response.usage_metadata
        return LLMResult(
            text=text,
            finish_reason=finish,
            input_tokens=getattr(usage, "prompt_token_count", None),
            output_tokens=getattr(usage, "candidates_token_count", None),
            provider=self.provider,
            model=self.model,
        )
