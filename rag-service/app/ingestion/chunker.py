"""Chunking (plan §6.4). Đếm token bằng tiktoken cl100k_base (tokenizer của text-embedding-3).

- Post ≤ 600 token → 1 chunk; dài hơn → chia đệ quy ~500 token, overlap 80.
- Comment → 1 chunk (cắt ở 600 token).
- File → theo trang/slide: GỘP các trang liền nhau tới ~600 token và tối đa 3 trang (slide thường chỉ 50–150
  token/trang, để riêng từng slide thì chunk quá ít ngữ cảnh); trang dài hơn → chia đệ quy, overlap 100.
  Mỗi chunk ghi page_from–page_to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import tiktoken

from app.ingestion.extractors.base import ExtractedDocument

POST_SINGLE_MAX = 600
POST_CHUNK, POST_OVERLAP = 500, 80
COMMENT_MAX = 600
FILE_CHUNK, FILE_OVERLAP = 600, 100
# Gộp tối đa 3 trang/chunk: trích dẫn chỉ đúng vị trí (vd "Trang 3–5" thay vì "Trang 2–32" với slide ít chữ).
FILE_MAX_PAGES = 3

_SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text))


def truncate_tokens(text: str, max_tokens: int) -> str:
    tokens = _encoding().encode(text)
    return text if len(tokens) <= max_tokens else _encoding().decode(tokens[:max_tokens]).rstrip() + "…"


@dataclass
class TextChunk:
    content: str
    token_count: int
    page_from: int | None = None
    page_to: int | None = None


def _split_recursive(text: str, max_tokens: int, separators: list[str]) -> list[str]:
    """Tách thành các mẩu ≤ max_tokens, ưu tiên ranh giới đoạn → dòng → câu → từ."""
    if count_tokens(text) <= max_tokens:
        return [text]
    if not separators:
        tokens = _encoding().encode(text)
        return [_encoding().decode(tokens[i:i + max_tokens]) for i in range(0, len(tokens), max_tokens)]
    sep, rest = separators[0], separators[1:]
    parts = [p for p in text.split(sep) if p.strip()]
    if len(parts) <= 1:
        return _split_recursive(text, max_tokens, rest)
    pieces: list[str] = []
    for i, part in enumerate(parts):
        piece = part + (sep.rstrip() if sep.strip() and i < len(parts) - 1 else "")
        pieces.extend(_split_recursive(piece, max_tokens, rest))
    return pieces


def _merge_with_overlap(pieces: list[str], max_tokens: int, overlap: int) -> list[str]:
    """Gộp các mẩu nhỏ thành chunk ~max_tokens; chunk sau lặp lại ~overlap token cuối của chunk trước."""
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for piece in pieces:
        piece_tokens = count_tokens(piece)
        if current and current_tokens + piece_tokens > max_tokens:
            chunks.append("\n".join(current).strip())
            tail: list[str] = []
            tail_tokens = 0
            for prev in reversed(current):
                t = count_tokens(prev)
                if tail_tokens + t > overlap:
                    break
                tail.insert(0, prev)
                tail_tokens += t
            current, current_tokens = tail, tail_tokens
        current.append(piece)
        current_tokens += piece_tokens
    if current:
        chunks.append("\n".join(current).strip())
    return [c for c in chunks if c]


def split_text(text: str, max_tokens: int, overlap: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if count_tokens(text) <= max_tokens:
        return [text]
    # chừa chỗ cho overlap để chunk cuối không vượt quá giới hạn
    pieces = _split_recursive(text, max(50, max_tokens - overlap), _SEPARATORS)
    return _merge_with_overlap(pieces, max_tokens, overlap)


def chunk_post(content: str) -> list[TextChunk]:
    content = content.strip()
    if count_tokens(content) <= POST_SINGLE_MAX:
        parts = [content]
    else:
        parts = split_text(content, POST_CHUNK, POST_OVERLAP)
    return [TextChunk(p, count_tokens(p)) for p in parts]


def chunk_comment(content: str) -> list[TextChunk]:
    text = truncate_tokens(content.strip(), COMMENT_MAX)
    return [TextChunk(text, count_tokens(text))]


def chunk_document(document: ExtractedDocument, max_tokens: int = FILE_CHUNK,
                   overlap: int = FILE_OVERLAP, max_pages: int = FILE_MAX_PAGES) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    buffer: list[str] = []
    buffer_tokens = 0
    buffer_from: int | None = None
    buffer_to: int | None = None

    def flush() -> None:
        nonlocal buffer, buffer_tokens, buffer_from, buffer_to
        if buffer:
            text = "\n\n".join(buffer)
            chunks.append(TextChunk(text, count_tokens(text), buffer_from, buffer_to))
        buffer, buffer_tokens, buffer_from, buffer_to = [], 0, None, None

    for page in document.pages:
        text = page.text.strip()
        if not text:
            continue
        tokens = count_tokens(text)
        if tokens > max_tokens:
            flush()
            for part in split_text(text, max_tokens, overlap):
                chunks.append(TextChunk(part, count_tokens(part), page.number, page.number))
            continue
        if buffer and (buffer_tokens + tokens > max_tokens or len(buffer) >= max_pages):
            flush()
        buffer.append(text)
        buffer_tokens += tokens
        buffer_from = buffer_from if buffer_from is not None else page.number
        buffer_to = page.number
    flush()
    return chunks


_TRIVIAL_COMMENTS = re.compile(
    r"^(cảm ơn|cám ơn|thanks?|thank you|tks|ok+|oke|\+1|hay quá|hay|chuẩn|đúng rồi|like|👍)[\s!.]*$",
    re.IGNORECASE,
)


def is_trivial(text: str | None, min_chars: int = 20) -> bool:
    """Nội dung quá ngắn / vô nghĩa → không index (plan §6.1)."""
    if not text:
        return True
    stripped = text.strip()
    return len(stripped) < min_chars or bool(_TRIVIAL_COMMENTS.match(stripped))
