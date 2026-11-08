import pytest

from app.llm.base import ChatMessage, GenerationParams
from app.llm.errors import (
    ProviderAuthError,
    ProviderRateLimitError,
    ProviderServerError,
    error_from_status,
)
from app.llm.fake_client import FakeLLMClient
from app.llm.resilient import ResilientLLM
from app.llm.retry import RetryPolicy, call_with_retry

MESSAGES = [ChatMessage(role="user", content="hi")]
PARAMS = GenerationParams()
FAST = RetryPolicy(max_attempts=3, base_delay_s=0.0, max_delay_s=0.0, deadline_s=5)


async def test_retries_transient_errors_then_succeeds():
    client = FakeLLMClient([ProviderRateLimitError("429"), ProviderServerError("503"), "OK"])
    result = await ResilientLLM(client, FAST).generate(MESSAGES, PARAMS)
    assert result.text == "OK"
    assert result.attempts == 3


async def test_does_not_retry_auth_error():
    client = FakeLLMClient([ProviderAuthError("bad key"), "never"])
    with pytest.raises(ProviderAuthError):
        await ResilientLLM(client, FAST).generate(MESSAGES, PARAMS)
    assert len(client.calls) == 1


async def test_gives_up_after_max_attempts():
    client = FakeLLMClient([ProviderServerError("1"), ProviderServerError("2"), ProviderServerError("3")])
    with pytest.raises(ProviderServerError):
        await ResilientLLM(client, FAST).generate(MESSAGES, PARAMS)
    assert len(client.calls) == 3


async def test_fallback_used_only_for_retryable_errors():
    primary = FakeLLMClient([ProviderServerError("x")] * 3, provider="gemini")
    fallback = FakeLLMClient(["from fallback"], provider="deepseek")
    result = await ResilientLLM(primary, FAST, fallback).generate(MESSAGES, PARAMS)
    assert result.provider == "deepseek"

    primary = FakeLLMClient([ProviderAuthError("x")], provider="gemini")
    fallback = FakeLLMClient(["unused"], provider="deepseek")
    with pytest.raises(ProviderAuthError):
        await ResilientLLM(primary, FAST, fallback).generate(MESSAGES, PARAMS)
    assert fallback.calls == []


async def test_stops_when_backoff_would_exceed_deadline():
    clock = iter([0.0, 0.0, 0.0, 100.0]).__next__
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    async def always_fail(_remaining: float):
        raise ProviderRateLimitError("429", retry_after_s=60)

    with pytest.raises(ProviderRateLimitError):
        await call_with_retry(always_fail, RetryPolicy(deadline_s=10), op_name="t", sleep=fake_sleep, clock=clock)
    assert sleeps == []  # Retry-After 60s > deadline 10s → không chờ


@pytest.mark.parametrize(("status", "cls"), [
    (429, ProviderRateLimitError), (401, ProviderAuthError), (503, ProviderServerError),
])
def test_status_mapping(status, cls):
    assert isinstance(error_from_status(status, "m", provider="p"), cls)


def test_gemini_retry_delay_parsed_from_error():
    from app.llm.gemini_client import retry_delay_from

    error = Exception("429 RESOURCE_EXHAUSTED. {'error': {'details': [{'@type': 'RetryInfo', 'retryDelay': '34s'}]}}")
    assert retry_delay_from(error) == 34.0
    assert retry_delay_from(Exception("500 boom")) is None
