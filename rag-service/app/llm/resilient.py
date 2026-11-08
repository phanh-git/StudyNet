"""Bọc LLMClient bằng retry + (tùy chọn) fallback provider (§11.1, §11.2)."""

from __future__ import annotations

import logging

from app.llm.base import ChatMessage, GenerationParams, LLMClient, LLMResult
from app.llm.errors import ProviderError
from app.llm.retry import RetryPolicy, call_with_retry

log = logging.getLogger(__name__)


class ResilientLLM:
    def __init__(self, primary: LLMClient, policy: RetryPolicy, fallback: LLMClient | None = None) -> None:
        self.primary = primary
        self.fallback = fallback
        self.policy = policy

    @property
    def provider(self) -> str:
        return self.primary.provider

    @property
    def model(self) -> str:
        return self.primary.model

    async def _run(self, client: LLMClient, messages: list[ChatMessage], params: GenerationParams,
                   policy: RetryPolicy) -> LLMResult:
        async def attempt(remaining_s: float) -> LLMResult:
            capped = params.model_copy(update={"timeout_s": min(params.timeout_s, remaining_s)})
            return await client.generate(messages, capped)

        result, attempts = await call_with_retry(attempt, policy, op_name=f"llm[{client.provider}]")
        result.attempts = attempts
        return result

    async def generate(self, messages: list[ChatMessage], params: GenerationParams) -> LLMResult:
        try:
            return await self._run(self.primary, messages, params, self.policy)
        except ProviderError as error:
            if self.fallback is None or not error.retryable:
                raise
            log.warning("Primary %s lỗi (%s) → chuyển sang fallback %s",
                        self.primary.provider, error, self.fallback.provider)
            single_try = RetryPolicy(max_attempts=1, deadline_s=self.policy.deadline_s)
            return await self._run(self.fallback, messages, params, single_try)
