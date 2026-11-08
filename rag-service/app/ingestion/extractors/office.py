"""Trích xuất DOCX / PPTX / XLSX / TXT (plan §6.3). Mỗi "trang" của kết quả là:
  - DOCX: một section (bắt đầu bằng Heading) – không có số trang thật nên number = thứ tự section;
  - PPTX: một slide (title + body + notes);
  - XLSX: một sheet (giới hạn 2000 dòng, các ô nối bằng " | ");
  - TXT/MD: các đoạn ~3000 ký tự.
"""

from __future__ import annotations

import io
from typing import BinaryIO

from app.ingestion.extractors.base import ExtractedDocument, ExtractedPage
from app.ingestion.normalizer import collapse_spaces, nfc

MAX_XLSX_ROWS = 2000


def _clean_lines(text: str) -> str:
    lines = [collapse_spaces(line) for line in nfc(text).splitlines()]
    return "\n".join(line for line in lines if line)


def _finish(file_name: str, pages: list[ExtractedPage], total: int) -> ExtractedDocument:
    pages = [p for p in pages if p.text.strip()]
    if not pages:
        return ExtractedDocument(file_name, [], total, skip_reason="không trích được nội dung chữ")
    return ExtractedDocument(file_name, pages, total)


def extract_docx(source: BinaryIO, *, file_name: str) -> ExtractedDocument:
    from docx import Document

    document = Document(source)
    sections: list[list[str]] = [[]]
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
        if style.startswith("heading") or style == "title":
            if sections[-1]:
                sections.append([])
        sections[-1].append(text)
    for table in document.tables:
        rows = [" | ".join(cell.text.strip() for cell in row.cells if cell.text.strip()) for row in table.rows]
        sections.append([row for row in rows if row])
    pages = [ExtractedPage(number=i + 1, text=_clean_lines("\n".join(lines))) for i, lines in enumerate(sections)]
    return _finish(file_name, pages, len(sections))


def extract_pptx(source: BinaryIO, *, file_name: str) -> ExtractedDocument:
    from pptx import Presentation

    presentation = Presentation(source)
    pages: list[ExtractedPage] = []
    for index, slide in enumerate(presentation.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells if cell.text.strip()))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"Ghi chú: {notes}")
        pages.append(ExtractedPage(number=index, text=_clean_lines("\n".join(parts))))
    return _finish(file_name, pages, len(presentation.slides))


def extract_xlsx(source: BinaryIO, *, file_name: str) -> ExtractedDocument:
    from openpyxl import load_workbook

    workbook = load_workbook(source, read_only=True, data_only=True)
    pages: list[ExtractedPage] = []
    for index, sheet in enumerate(workbook.worksheets, start=1):
        rows: list[str] = []
        for row in sheet.iter_rows(values_only=True):
            cells = [str(value).strip() for value in row if value is not None and str(value).strip()]
            if cells:
                rows.append(" | ".join(cells))
            if len(rows) >= MAX_XLSX_ROWS:
                break
        if rows:
            pages.append(ExtractedPage(number=index, text=_clean_lines(f"Sheet: {sheet.title}\n" + "\n".join(rows))))
    total = len(workbook.worksheets)
    workbook.close()
    return _finish(file_name, pages, total)


def extract_text_file(source: BinaryIO, *, file_name: str, block_chars: int = 3000) -> ExtractedDocument:
    raw = source.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1258", errors="replace")
    text = _clean_lines(text)
    pages: list[ExtractedPage] = []
    buffer: list[str] = []
    size = 0
    for line in text.splitlines():
        buffer.append(line)
        size += len(line)
        if size >= block_chars:
            pages.append(ExtractedPage(number=len(pages) + 1, text="\n".join(buffer)))
            buffer, size = [], 0
    if buffer:
        pages.append(ExtractedPage(number=len(pages) + 1, text="\n".join(buffer)))
    return _finish(file_name, pages, len(pages))


def as_stream(data: bytes) -> BinaryIO:
    return io.BytesIO(data)
