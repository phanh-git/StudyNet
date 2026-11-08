"""Chọn extractor theo đuôi file (plan §6.1). Định dạng không hỗ trợ → ExtractedDocument.skip_reason."""

from __future__ import annotations

import io

from app.ingestion.extractors.base import ExtractedDocument, ExtractedPage
from app.ingestion.extractors.office import extract_docx, extract_pptx, extract_text_file, extract_xlsx
from app.ingestion.extractors.pdf import extract_pdf

# Tăng khi đổi logic trích xuất/làm sạch → content_hash đổi → tài liệu được index lại.
EXTRACTOR_VERSION = "pdfplumber-v1+chunk3p"

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md"}
UNSUPPORTED_REASONS = {
    ".doc": "định dạng .doc cũ chưa hỗ trợ (hãy lưu lại thành .docx)",
    ".ppt": "định dạng .ppt cũ chưa hỗ trợ (hãy lưu lại thành .pptx)",
    ".xls": "định dạng .xls cũ chưa hỗ trợ (hãy lưu lại thành .xlsx)",
    ".zip": "file nén không được index",
    ".rar": "file nén không được index",
}


def extension_of(file_name: str | None) -> str:
    if not file_name or "." not in file_name:
        return ""
    return "." + file_name.rsplit(".", 1)[-1].lower()


def unsupported_reason(file_name: str | None, file_type: str | None) -> str | None:
    ext = extension_of(file_name)
    if (file_type or "").startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}:
        return "ảnh không được index (chưa hỗ trợ OCR)"
    if ext in SUPPORTED_EXTENSIONS:
        return None
    return UNSUPPORTED_REASONS.get(ext, f"định dạng '{ext or 'không rõ'}' chưa hỗ trợ")


def extract(data: bytes, file_name: str) -> ExtractedDocument:
    ext = extension_of(file_name)
    stream = io.BytesIO(data)
    if ext == ".pdf":
        return extract_pdf(stream, file_name=file_name)
    if ext == ".docx":
        return extract_docx(stream, file_name=file_name)
    if ext == ".pptx":
        return extract_pptx(stream, file_name=file_name)
    if ext == ".xlsx":
        return extract_xlsx(stream, file_name=file_name)
    if ext in {".txt", ".md"}:
        return extract_text_file(stream, file_name=file_name)
    return ExtractedDocument(file_name, [], 0, skip_reason=unsupported_reason(file_name, None))


__all__ = ["EXTRACTOR_VERSION", "ExtractedDocument", "ExtractedPage", "extract", "unsupported_reason"]
