"""Chọn provider theo cấu hình. Đổi Gemini ↔ DeepSeek chỉ cần đổi LLM_PROVIDER (§10.3)."""

from __future__ import annotations

from app.config import LLMProviderName, Settings
from app.llm.base import LLMClient
from app.llm.errors import ConfigError
from app.llm.resilient import ResilientLLM
from app.llm.retry import RetryPolicy


def build_llm_client(provider: LLMProviderName, settings: Settings) -> LLMClient:
    if provider == "gemini":
        key = settings.gemini_api_key.get_secret_value()
        if not key:
            raise ConfigError("Thiếu GEMINI_API_KEY trong .env")
        if not settings.gemini_model:
            raise ConfigError("Thiếu GEMINI_MODEL trong .env (copy model id từ Google AI Studio)")
        from app.llm.gemini_client import GeminiClient

        return GeminiClient(api_key=key, model=settings.gemini_model,
                            thinking_budget=settings.gemini_thinking_budget)

    if provider == "deepseek":
        key = settings.deepseek_api_key.get_secret_value()
        if not key:
            raise ConfigError("Thiếu DEEPSEEK_API_KEY trong .env")
        from app.llm.openai_compat import OpenAICompatibleClient

        return OpenAICompatibleClient(provider="deepseek", api_key=key, model=settings.deepseek_model,
                                      base_url=settings.deepseek_base_url)

    raise ConfigError(f"LLM_PROVIDER không hợp lệ: {provider}")


def build_retry_policy(settings: Settings) -> RetryPolicy:
    return RetryPolicy(
        max_attempts=settings.retry_max_attempts,
        base_delay_s=settings.retry_base_delay_s,
        max_delay_s=settings.retry_max_delay_s,
        deadline_s=settings.llm_deadline_s,
    )


def build_llm(settings: Settings) -> ResilientLLM:
    primary = build_llm_client(settings.llm_provider, settings)
    fallback = None
    if settings.llm_fallback_provider and settings.llm_fallback_provider != settings.llm_provider:
        fallback = build_llm_client(settings.llm_fallback_provider, settings)
    return ResilientLLM(primary, build_retry_policy(settings), fallback)
