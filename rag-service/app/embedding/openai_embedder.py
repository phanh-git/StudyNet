"""OpenAI text-embedding-3-large, cắt chiều bằng tham số `dimensions` (phương án A, §6.6)."""

from __future__ import annotations

import asyncio

import openai
from openai import AsyncOpenAI

from app.config import Settings
from app.llm.errors import ConfigError, ProviderTimeoutError
from app.llm.openai_compat import map_openai_error
from app.llm.retry import RetryPolicy, call_with_retry


class OpenAIEmbedder:
    provider = "openai"

    def __init__(self, *, api_key: str, model_name: str, dims: int, batch_size: int,
                 timeout_s: float, policy: RetryPolicy) -> None:
        self.model_name = model_name
        self.dims = dims
        self._batch_size = batch_size
        self._timeout_s = timeout_s
        self._policy = policy
        self._client = AsyncOpenAI(api_key=api_key, max_retries=0)

    @classmethod
    def from_settings(cls, settings: Settings) -> OpenAIEmbedder:
        key = settings.openai_api_key.get_secret_value()
        if not key:
            raise ConfigError("Thiếu OPENAI_API_KEY trong .env")
        policy = RetryPolicy(
            max_attempts=settings.retry_max_attempts,
            base_delay_s=settings.retry_base_delay_s,
            max_delay_s=settings.retry_max_delay_s,
            deadline_s=settings.embedding_timeout_s * settings.retry_max_attempts,
        )
        return cls(api_key=key, model_name=settings.embedding_model, dims=settings.embedding_dims,
                   batch_size=settings.embedding_batch_size, timeout_s=settings.embedding_timeout_s,
                   policy=policy)

    async def _embed_batch(self, batch: list[str], timeout_s: float) -> list[list[float]]:
        try:
            response = await asyncio.wait_for(
                self._client.embeddings.create(model=self.model_name, input=batch, dimensions=self.dims),
                timeout=timeout_s,
            )
        except TimeoutError as error:
            raise ProviderTimeoutError(f"embedding quá {timeout_s}s", provider=self.provider) from error
        except openai.OpenAIError as error:
            raise map_openai_error(error, self.provider) from error
        return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start:start + self._batch_size]
            result, _ = await call_with_retry(
                lambda remaining, b=batch: self._embed_batch(b, min(self._timeout_s, remaining)),
                self._policy,
                op_name="embedding[openai]",
            )
            vectors.extend(result)
        return vectors
