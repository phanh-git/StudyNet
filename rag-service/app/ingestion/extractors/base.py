from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ExtractedPage:
    number: int                     # 1-based, trang/slide gốc
    text: str
    flags: list[str] = field(default_factory=list)   # vd: "low_text"

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class ExtractedDocument:
    file_name: str
    pages: list[ExtractedPage]
    total_pages: int                # số trang gốc (trước khi bỏ trang trùng)
    skip_reason: str | None = None  # khác None → documents.status = SKIPPED
    stats: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)
