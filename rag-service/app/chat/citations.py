"""Hậu xử lý câu trả lời của LLM (plan §5.2 bước ⑰, §11.3).

- Tách marker [S#] (cả dạng [S1][S3] và [S1, S3]).
- Bỏ marker trỏ tới id không tồn tại (không retry).
- Đánh số lại theo thứ tự xuất hiện → [1], [2]... và dựng danh sách citation TỪ PHÍA SERVER
  (LLM không thể bịa link – plan §12.4).
- Nhận diện [[NO_ANSWER]]: ở đầu → không có câu trả lời; lẫn giữa câu trả lời có nội dung → trả lời một phần.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.ingestion.normalizer import normalize_for_search
from app.retrieval.context_builder import page_attr
from app.retrieval.fusion import RankedSource

NO_ANSWER_MARK = "[[NO_ANSWER]]"
_MARKER_GROUP = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")
_SID = re.compile(r"S\d+")
SNIPPET_CHARS = 220

PROBLEM_NO_CITATIONS = "Câu trả lời chưa gắn trích dẫn [S#] nào cho các ý lấy từ nguồn."
PROBLEM_INVALID_IDS = "Có trích dẫn tới id không tồn tại trong <sources>: {ids}."


@dataclass
class ProcessedAnswer:
    text: str
    citations: list[dict]
    no_answer: bool
    problems: list[str] = field(default_factory=list)
    invalid_ids: list[str] = field(default_factory=list)


def snippet(text: str, limit: int = SNIPPET_CHARS, focus_terms: list[str] | None = None) -> str:
    """Đoạn trích hiển thị trên thẻ nguồn: bắt đầu từ dòng khớp nhiều từ khóa câu hỏi nhất (nếu có)."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    start = 0
    if focus_terms and len(lines) > 1:
        scores = [sum(1 for term in focus_terms if term in normalize_for_search(line)) for line in lines]
        best = max(range(len(lines)), key=lambda i: (scores[i], -i))
        if scores[best] > 0:
            # lùi 1 dòng nếu dòng trước là tiêu đề/ý cha ngắn để giữ ngữ cảnh
            start = best - 1 if best > 0 and len(lines[best - 1]) < 60 else best
    flat = " ".join(" ".join(lines[start:]).split())
    prefix = "… " if start > 0 else ""
    return prefix + (flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…")


def citation_link(source: RankedSource) -> str:
    head = source.head
    link = f"/groups/{head.group_id}?post={head.post_id}"
    return link + (f"&comment={head.comment_id}" if head.comment_id else "")


def citation_for(source: RankedSource, number: int, focus_terms: list[str] | None = None) -> dict:
    head = source.head
    return {
        "n": number,
        "sourceType": head.source_type,
        "postId": head.post_id,
        "commentId": head.comment_id,
        "groupId": head.group_id,
        "groupName": head.group_name,
        "subjectName": head.subject_name,
        "postType": head.post_type,
        "fileName": head.file_name if head.source_type == "ATTACHMENT" else None,
        "page": page_attr(source),
        "authorName": head.author_name,
        "createdAt": head.created_at.isoformat() if head.created_at else None,
        "snippet": snippet(source.content, focus_terms=focus_terms),
        "link": citation_link(source),
    }


_LATEX_SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "epsilon": "ε", "eta": "η",
    "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "sigma": "σ", "Sigma": "Σ", "omega": "ω",
    "nabla": "∇", "partial": "∂", "sum": "∑", "times": "×", "cdot": "·", "leq": "≤", "geq": "≥", "neq": "≠",
    "approx": "≈", "rightarrow": "→", "to": "→", "infty": "∞",
}
# chỉ đoạn $...$ có chứa lệnh LaTeX (\eta, \frac...) – không đụng tới "$5 và $6"
_INLINE_MATH = re.compile(r"\$([^$\n]{0,40}\\[A-Za-z]+[^$\n]{0,40})\$")
_LATEX_CMD = re.compile(r"\\([A-Za-z]+)")


def strip_simple_latex(text: str) -> str:
    """Model đôi khi vẫn dùng LaTeX inline ($\\eta$) dù prompt cấm → đổi thành Unicode để FE không hiện ký tự thô."""
    def inline(match: re.Match[str]) -> str:
        return _LATEX_CMD.sub(lambda m: _LATEX_SYMBOLS.get(m.group(1), m.group(0)), match.group(1)).strip()

    return _INLINE_MATH.sub(inline, text)


def _tidy(text: str) -> str:
    text = strip_simple_latex(text)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)      # "abc [1] ." → "abc [1]."
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def process_answer(raw: str, sources: list[RankedSource], focus_terms: list[str] | None = None) -> ProcessedAnswer:
    text = raw.strip()
    by_sid = {s.sid: s for s in sources}

    no_answer = False
    if text.startswith(NO_ANSWER_MARK):
        no_answer = True
        text = text[len(NO_ANSWER_MARK):].strip()
    elif NO_ANSWER_MARK in text:
        text = text.replace(NO_ANSWER_MARK, "").strip()     # trả lời một phần → giữ nội dung

    numbering: dict[str, int] = {}
    invalid: list[str] = []

    def replace(match: re.Match[str]) -> str:
        rendered = []
        for sid in _SID.findall(match.group(1)):
            if sid not in by_sid:
                if sid not in invalid:
                    invalid.append(sid)
                continue
            number = numbering.setdefault(sid, len(numbering) + 1)
            marker = f"[{number}]"
            if marker not in rendered:
                rendered.append(marker)
        return "".join(rendered)

    text = _tidy(_MARKER_GROUP.sub(replace, text))
    citations = [citation_for(by_sid[sid], number, focus_terms) for sid, number in numbering.items()]

    if no_answer:
        # NO_ANSWER không được kèm trích dẫn (không có nguồn hỗ trợ)
        text = _tidy(re.sub(r"\[\d+\]", "", text))
        citations = []

    problems: list[str] = []
    if invalid:
        problems.append(PROBLEM_INVALID_IDS.format(ids=", ".join(invalid)))
    if not no_answer and not citations:
        problems.append(PROBLEM_NO_CITATIONS)
    return ProcessedAnswer(text=text, citations=citations, no_answer=no_answer, problems=problems,
                           invalid_ids=invalid)


def sources_only_citations(sources: list[RankedSource], limit: int = 5,
                           focus_terms: list[str] | None = None) -> list[dict]:
    return [citation_for(source, i, focus_terms) for i, source in enumerate(sources[:limit], start=1)]


def hide_citations_outside(citations: list[dict] | None, allowed_group_ids: set[int]) -> list[dict]:
    """Plan §12.1 S5: xem lại lịch sử → ẩn trích dẫn của nhóm mà user không còn quyền."""
    result = []
    for citation in citations or []:
        if citation.get("groupId") in allowed_group_ids:
            result.append(citation)
        else:
            result.append({"n": citation.get("n"), "hidden": True})
    return result
