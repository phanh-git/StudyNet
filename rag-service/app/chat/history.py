"""Định dạng lịch sử hội thoại cho prompt (plan §5.2 bước ⑨: ≤ 6 lượt, mỗi lượt ≤ 500 token)."""

from __future__ import annotations

import re

from app.ingestion.chunker import truncate_tokens

_CITATION = re.compile(r"\[\d+\]")
ROLE_LABELS = {"user": "Người dùng", "assistant": "Trợ lý"}


def format_history(messages: list[dict], max_tokens_per_message: int = 500) -> str:
    lines = []
    for message in messages:
        content = message["content"]
        if message["role"] == "assistant":
            content = _CITATION.sub("", content)
        content = truncate_tokens(" ".join(content.split()), max_tokens_per_message)
        lines.append(f"{ROLE_LABELS.get(message['role'], message['role'])}: {content}")
    return "\n".join(lines)
