"""Xử lý câu hỏi cho keyword search (plan §8.1).

Câu hỏi → lower + bỏ dấu (khớp cột content_norm) → bỏ stopword → nối các từ bằng `|` (OR).
Không dùng websearch_to_tsquery vì nó AND mọi từ – quá chặt với câu hỏi tự nhiên.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.ingestion.normalizer import normalize_for_search

_TOKEN = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=1)
def stopwords() -> frozenset[str]:
    path = Path(__file__).with_name("stopwords_vi.txt")
    words = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return frozenset(w for w in words if w and not w.startswith("#"))


def keyword_terms(question: str) -> list[str]:
    seen: list[str] = []
    for token in _TOKEN.findall(normalize_for_search(question)):
        if token in stopwords() or (len(token) < 2 and not token.isdigit()):
            continue
        if token not in seen:
            seen.append(token)
    return seen


def build_tsquery(question: str) -> str | None:
    """Trả về chuỗi cho `to_tsquery('simple', ...)`; token chỉ gồm [a-z0-9] nên an toàn với cú pháp tsquery."""
    terms = keyword_terms(question)
    return " | ".join(terms) if terms else None
