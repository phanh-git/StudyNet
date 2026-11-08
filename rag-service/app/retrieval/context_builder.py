"""Dựng context cho prompt answer (plan §8.4).

- Lấy nguồn theo thứ tự `final`, dừng khi đủ `max_sources` hoặc hết `token_budget`.
- Gán id S1..Sn. Mỗi nguồn → thẻ <source ...>; escape &, <, > (và " trong thuộc tính) để nội dung do người
  dùng đăng không thể "đóng thẻ" rồi chèn chỉ dẫn giả (plan §12.4).
"""

from __future__ import annotations

from app.retrieval.fusion import RankedSource

SOURCE_TYPE_LABELS = {"POST": "Bài viết", "COMMENT": "Bình luận", "ATTACHMENT": "Tài liệu"}


def escape_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def escape_attr(value: str) -> str:
    return escape_text(value).replace('"', "&quot;").replace("\n", " ")


def select_sources(sources: list[RankedSource], *, max_sources: int, token_budget: int) -> list[RankedSource]:
    selected: list[RankedSource] = []
    used = 0
    for source in sources:
        if len(selected) >= max_sources:
            break
        if selected and used + source.token_count > token_budget:
            continue
        selected.append(source)
        used += source.token_count
    for i, source in enumerate(selected, start=1):
        source.sid = f"S{i}"
    return selected


def page_attr(source: RankedSource) -> str | None:
    if source.page_from is None:
        return None
    if source.page_to is None or source.page_to == source.page_from:
        return str(source.page_from)
    return f"{source.page_from}-{source.page_to}"


def format_source(source: RankedSource) -> str:
    head = source.head
    attrs = {
        "id": source.sid,
        "type": SOURCE_TYPE_LABELS.get(head.source_type, "Nguồn"),
        "group": head.group_name,
        "subject": head.subject_name,
        "author": head.author_name,
        "date": head.created_at.strftime("%Y-%m-%d") if head.created_at else None,
        "file": head.file_name if head.source_type == "ATTACHMENT" else None,
        "page": page_attr(source),
    }
    rendered = " ".join(f'{k}="{escape_attr(str(v))}"' for k, v in attrs.items() if v)
    return f"<source {rendered}>\n{escape_text(source.content)}\n</source>"


def build_context(sources: list[RankedSource]) -> str:
    return "\n".join(format_source(s) for s in sources)
