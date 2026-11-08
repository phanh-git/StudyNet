"""Trích xuất PDF bằng pdfplumber (MIT), thứ tự theo content stream (`use_text_flow`).

Chọn pdfplumber sau khi đo trên tài liệu thật (slide HUST xuất từ PowerPoint / macOS Quartz):
  - pypdf mất khoảng trắng giữa các âm tiết tiếng Việt ("Sốlượngcáctầng") ở 2.8% token;
  - pdfplumber + use_text_flow: ~0.02%, giữ đúng thứ tự đọc.

Các bước làm sạch:
  1. Map ký tự theo FONT: Wingdings (bullet bị trích thành 'n','q') → "•";
     Symbol (bảng mã Adobe Symbol: 'h'→η, 'D'→Δ, 'å'→∑, '¶'→∂...) → ký tự Unicode đúng;
     bỏ các mảnh ngoặc lớn của công thức.
  2. Mỗi trang: NFC, bỏ số trang, bỏ dòng rác công thức, gắn bullet đứng riêng vào dòng sau,
     nối dòng bị xuống hàng giữa câu.
  3. Cả tài liệu: bỏ header/footer lặp, bỏ trang animation trùng (trang i ⊆ trang i+1),
     phát hiện PDF scan.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from pathlib import Path
from typing import BinaryIO

import pdfplumber
from pdfplumber import utils

from app.ingestion.extractors.base import ExtractedDocument, ExtractedPage
from app.ingestion.normalizer import collapse_spaces, nfc, strip_accents

logging.getLogger("pdfminer").setLevel(logging.ERROR)

# ---- 1. Map theo font --------------------------------------------------------------------

# Adobe Symbol encoding → Unicode (chỉ các ký tự hay gặp trong slide toán/ML).
_SYMBOL_MAP = {
    **dict(zip("abcdefghijklmnopqrstuvwxyz", "αβχδεφγηιϕκλμνοπθρστυϖωξψζ", strict=True)),
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ", strict=True)),
    '"': "∀", "$": "∃", "'": "∋", "*": "∗", "@": "≅", "\\": "∴", "^": "⊥", "~": "∼",
    "¢": "′", "£": "≤", "¥": "∞", "«": "↔", "¬": "←", "®": "→", "°": "°", "±": "±", "²": "″",
    "³": "≥", "´": "×", "µ": "∝", "¶": "∂", "·": "•", "¸": "÷", "¹": "≠", "º": "≡", "»": "≈",
    "¼": "…", "Ä": "⊗", "Å": "⊕", "Æ": "∅", "Ç": "∩", "È": "∪", "É": "⊃", "Ê": "⊇", "Ì": "⊂",
    "Í": "⊆", "Î": "∈", "Ï": "∉", "Ð": "∠", "Ñ": "∇", "Ö": "√", "×": "⋅", "Ù": "∧", "Ú": "∨",
    "Þ": "⇒", "å": "∑", "ò": "∫",
}
# Mảnh ghép ngoặc/dấu tích phân lớn (0xE6–0xEF, 0xF3–0xFE) + ký tự không định nghĩa.
_SYMBOL_DROP = set("æçèéêëìíîïóôõö÷øùúûüýþð`")

_BULLET = "•"


def _font_family(fontname: str) -> str:
    return fontname.split("+", 1)[-1].lower()


def _map_char(char: dict, counters: Counter) -> dict | None:
    family = _font_family(char.get("fontname", ""))
    text = char["text"]
    if "wingdings" in family or "webdings" in family:
        counters["wingdings_bullets"] += 1
        return {**char, "text": _BULLET}
    if "symbol" in family:
        if text in _SYMBOL_DROP:
            counters["symbol_dropped"] += 1
            return None
        if text in _SYMBOL_MAP:
            counters["symbol_mapped"] += 1
            return {**char, "text": _SYMBOL_MAP[text]}
    return char


# ---- 2. Làm sạch từng trang -------------------------------------------------------------

_BULLET_CHARS = "•▪▫◦○●■□❑➢➤►✓–-·"
_BULLET_ONLY = re.compile(rf"^[{re.escape(_BULLET_CHARS)}]$")
_BULLET_PREFIX = re.compile(rf"^[{re.escape(_BULLET_CHARS)}]\s*(?=\S)")
_LIST_ITEM = re.compile(r"^(\d+[.)]|[a-zA-Z][.)]|[ivxIVX]+[.)])\s")
_SENTENCE_END = re.compile(r"[.:;!?…)\]”\"]$")
_WORD = re.compile(r"[^\W\d_]{3,}")
_VOWELS = re.compile(r"[aeiouy]")


def _is_noise_line(line: str) -> bool:
    """Dòng rác: nhãn công thức/sơ đồ kiểu '111 xwx', ')( 21111 21 xwxwfOut xx +='."""
    visible = line.replace(" ", "")
    if not visible:
        return True
    letters = sum(c.isalpha() for c in visible)
    if letters / len(visible) < 0.6:
        return True
    # "Từ thật" phải có nguyên âm: loại 'xwx', 'wx' (chỉ số công thức) nhưng giữ 'HDFS'? – không,
    # viết tắt toàn phụ âm vẫn còn nếu dòng có từ khác. Dòng chỉ gồm token không nguyên âm → rác.
    return not any(_VOWELS.search(strip_accents(w).lower()) for w in _WORD.findall(line))


def _clean_page(raw: str, page_number: int) -> list[str]:
    lines = [collapse_spaces(line) for line in nfc(raw).splitlines()]
    out: list[str] = []
    pending_bullet = False

    for line in lines:
        if not line or line == str(page_number):
            continue
        if _BULLET_ONLY.match(line):
            pending_bullet = True
            continue
        has_bullet = pending_bullet or bool(_BULLET_PREFIX.match(line))
        pending_bullet = False
        body = _BULLET_PREFIX.sub("", line)
        if _is_noise_line(body):
            continue
        if has_bullet:
            out.append(f"{_BULLET} {body}")
            continue
        # Nối dòng bị xuống hàng giữa câu: dòng trước chưa kết thúc câu, dòng này bắt đầu bằng chữ thường.
        if out and not _SENTENCE_END.search(out[-1]) and body[0].islower() and not _LIST_ITEM.match(body):
            out[-1] = f"{out[-1]} {body}"
        else:
            out.append(body)
    return out


# ---- 3. Mức tài liệu --------------------------------------------------------------------

def _remove_repeated_lines(pages: list[list[str]], ratio: float = 0.7) -> tuple[list[list[str]], int]:
    """Header/footer: dòng xuất hiện trên ≥ 70% số trang (tài liệu ≥ 4 trang).

    Không bao giờ xóa dòng ĐẦU của trang: đó thường là tiêu đề slide/mục (vd "2. KỸ THUẬT PHÂN LỚP
    TƯƠNG ĐƯƠNG" lặp ở nửa cuối bài giảng) – là nội dung, không phải header.
    """
    if len(pages) < 4:
        return pages, 0
    freq = Counter(line for page in pages for line in set(page))
    repeated = {line for line, count in freq.items() if count >= len(pages) * ratio}
    result, removed = [], 0
    for page in pages:
        kept = [line for i, line in enumerate(page) if i == 0 or line not in repeated]
        removed += len(page) - len(kept)
        result.append(kept)
    return result, removed


def _chars_to_text(page: pdfplumber.page.Page, chars: list[dict]) -> str:
    # Phải truyền layout_bbox/width/height của trang giống Page.extract_text; gọi utils.extract_text(chars)
    # trần làm lệch thứ tự bullet so với dòng chữ (đã kiểm chứng trên L10-neural-network.pdf).
    return utils.chars_to_textmap(
        chars, layout_bbox=page.bbox, layout_width=page.width, layout_height=page.height,
        x_tolerance=1.5, use_text_flow=True,
    ).as_string


def extract_pdf(source: Path | BinaryIO, *, file_name: str | None = None, max_pages: int = 300,
                min_avg_chars: int = 50, low_text_chars: int = 40) -> ExtractedDocument:
    file_name = file_name or (source.name if isinstance(source, Path) else "document.pdf")
    counters: Counter = Counter()
    raw_pages: list[list[str]] = []

    with pdfplumber.open(source) as pdf:
        total_pages = len(pdf.pages)
        if total_pages > max_pages:
            return ExtractedDocument(file_name, [], total_pages,
                                     skip_reason=f"quá {max_pages} trang ({total_pages})")
        raw_chars = 0
        for page in pdf.pages:
            chars = [m for c in page.chars if (m := _map_char(c, counters)) is not None]
            raw = _chars_to_text(page, chars) if chars else ""
            raw_chars += len(raw)
            raw_pages.append(_clean_page(raw, page.page_number))

    if total_pages and raw_chars / total_pages < min_avg_chars:
        return ExtractedDocument(file_name, [], total_pages,
                                 skip_reason="PDF scan / không có lớp chữ (cần OCR)",
                                 stats={"raw_chars": raw_chars})

    cleaned, repeated_removed = _remove_repeated_lines(raw_pages)

    pages: list[ExtractedPage] = []
    duplicates = 0
    for index, lines in enumerate(cleaned):
        if not lines:
            continue
        # Slide animation: nội dung trang này nằm trọn trong trang kế tiếp → bỏ, giữ bản đầy đủ.
        nxt = cleaned[index + 1] if index + 1 < len(cleaned) else None
        if nxt and set(lines) <= set(nxt):
            duplicates += 1
            continue
        text = "\n".join(lines)
        flags = ["low_text"] if len(text) < low_text_chars else []
        pages.append(ExtractedPage(number=index + 1, text=text, flags=flags))

    stats = {
        **counters,
        "repeated_lines_removed": repeated_removed,
        "duplicate_pages_removed": duplicates,
        "empty_pages": sum(1 for lines in cleaned if not lines),
    }
    return ExtractedDocument(file_name, pages, total_pages, stats=stats)
