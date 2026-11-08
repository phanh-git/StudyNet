"""Logging chuẩn (stdlib). Mỗi request chat có request_id từ Spring (X-Request-Id) – plan §17 X9."""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar

from app.config import Settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def setup_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_RequestIdFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s [%(name)s] [req=%(request_id)s] %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level.upper())
    for noisy in ("httpx", "httpx2", "httpcore", "openai", "google_genai", "pdfminer", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
