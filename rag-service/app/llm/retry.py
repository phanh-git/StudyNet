"""Retry với exponential backoff + jitter + deadline tổng (§11.1).

Chỉ retry `ProviderError.retryable`. Tôn trọng Retry-After nếu provider trả về.
Hàm được gọi nhận `remaining_s` để tự giới hạn timeout của từng lần thử theo deadline.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.llm.errors import ProviderDeadlineExceededError, ProviderError

log = logging.getLogger(__name__)



@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 8.0
    deadline_s: float = 30.0


def backoff_delay(attempt: int, policy: RetryPolicy, retry_after_s: float | None = None) -> float:
    """attempt bắt đầu từ 1 (lần thử vừa thất bại)."""
    exp = min(policy.max_delay_s, policy.base_delay_s * (2 ** (attempt - 1)))
    delay = exp / 2 + random.uniform(0, exp / 2)  # equal jitter
    if retry_after_s is not None:
        delay = max(delay, retry_after_s)
    return delay


async def call_with_retry[T](
    fn: Callable[[float], Awaitable[T]],
    policy: RetryPolicy,
    *,
    op_name: str,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[T, int]:
    """Trả về (kết quả, số lần thử)."""
    start = clock()
    attempt = 0
    while True:
        attempt += 1
        remaining = policy.deadline_s - (clock() - start)
        if remaining <= 0:
            raise ProviderDeadlineExceededError(f"{op_name}: hết deadline {policy.deadline_s}s")
        try:
            return await fn(remaining), attempt
        except ProviderError as error:
            if not error.retryable or attempt >= policy.max_attempts:
                raise
            delay = backoff_delay(attempt, policy, error.retry_after_s)
            if (clock() - start) + delay >= policy.deadline_s:
                raise
            log.warning(
                "%s thất bại (lần %d/%d): %s – thử lại sau %.2fs",
                op_name, attempt, policy.max_attempts, error, delay,
            )
            await sleep(delay)
