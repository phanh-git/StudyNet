"""Chuẩn hóa văn bản tiếng Việt (§6.3, §8.1).

- `nfc`: đưa về Unicode NFC (PDF xuất từ PowerPoint hay lẫn NFD: "ạ" = "a" + U+0323).
- `strip_accents`: bỏ dấu ("Đề cương" → "De cuong") – dùng cho keyword search không dấu.
- `normalize_for_search`: lower + bỏ dấu + gộp khoảng trắng → cột `content_norm`.
"""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"[ \t  -​]+")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def collapse_spaces(text: str) -> str:
    return _WS.sub(" ", text).strip()


def strip_accents(text: str) -> str:
    text = nfc(text).replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_for_search(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text).lower()).strip()
