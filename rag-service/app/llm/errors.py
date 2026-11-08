"""Lỗi chung cho mọi provider (LLM + embedding).

Adapter của từng SDK phải quy đổi exception gốc về các lớp dưới đây, để logic retry
(`app/llm/retry.py`) không phụ thuộc vào provider nào.
"""

from __future__ import annotations


class ProviderError(Exception):
    retryable: bool = False
    code: str = "PROVIDER_ERROR"

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        status_code: int | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retry_after_s = retry_after_s

    def __str__(self) -> str:
        prefix = f"[{self.provider}] " if self.provider else ""
        status = f" (HTTP {self.status_code})" if self.status_code else ""
        return f"{prefix}{self.code}{status}: {self.args[0]}"


# ---- Tạm thời → retry ----
class ProviderRateLimitError(ProviderError):
    retryable = True
    code = "RATE_LIMITED"


class ProviderTimeoutError(ProviderError):
    retryable = True
    code = "TIMEOUT"


class ProviderConnectionError(ProviderError):
    retryable = True
    code = "CONNECTION_ERROR"


class ProviderServerError(ProviderError):
    retryable = True
    code = "SERVER_ERROR"


class ProviderEmptyOutputError(ProviderError):
    retryable = True
    code = "EMPTY_OUTPUT"


# ---- Vĩnh viễn → không retry ----
class ProviderAuthError(ProviderError):
    code = "AUTH_ERROR"


class ProviderBadRequestError(ProviderError):
    code = "BAD_REQUEST"


class ProviderSafetyBlockedError(ProviderError):
    code = "SAFETY_BLOCKED"


class ProviderDeadlineExceededError(ProviderError):
    """Hết deadline tổng của request – không retry tiếp."""

    code = "DEADLINE_EXCEEDED"


class ConfigError(Exception):
    """Thiếu/sai cấu hình (API key, model id...)."""


def error_from_status(
    status_code: int | None,
    message: str,
    *,
    provider: str,
    retry_after_s: float | None = None,
) -> ProviderError:
    kwargs = {"provider": provider, "status_code": status_code, "retry_after_s": retry_after_s}
    if status_code is None:
        return ProviderServerError(message, **kwargs)
    if status_code == 429:
        return ProviderRateLimitError(message, **kwargs)
    if status_code in (401, 403):
        return ProviderAuthError(message, **kwargs)
    if status_code == 408:
        return ProviderTimeoutError(message, **kwargs)
    if status_code >= 500:
        return ProviderServerError(message, **kwargs)
    return ProviderBadRequestError(message, **kwargs)


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None
