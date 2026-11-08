"""Gộp kết quả (plan §8.3): RRF + boost tương tác/loại tài liệu + dedupe theo document + gộp chunk liền kề.

    rrf(c)   = Σ 1/(k + rank)        (thiếu rank nào thì bỏ hạng tử đó)
    boost(c) = w_eng · log1p(engagement)/log1p(max_engagement) + w_type · [MATERIAL & ATTACHMENT]
    final    = rrf · (1 + boost)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.retrieval.hybrid_search import Candidate


@dataclass
class RankedSource:
    """Một nguồn đưa vào context: 1 chunk, hoặc nhiều chunk liền kề của cùng document đã gộp."""

    candidates: list[Candidate]
    final: float
    sid: str = ""                      # "S1", "S2"... gán ở context_builder
    extra: dict = field(default_factory=dict)

    @property
    def head(self) -> Candidate:
        return self.candidates[0]

    @property
    def content(self) -> str:
        return "\n".join(c.content for c in sorted(self.candidates, key=lambda c: c.chunk_index))

    @property
    def token_count(self) -> int:
        return sum(c.token_count for c in self.candidates)

    @property
    def page_from(self) -> int | None:
        pages = [c.page_from for c in self.candidates if c.page_from is not None]
        return min(pages) if pages else None

    @property
    def page_to(self) -> int | None:
        pages = [c.page_to for c in self.candidates if c.page_to is not None]
        return max(pages) if pages else None

    @property
    def max_vec_sim(self) -> float | None:
        sims = [c.vec_sim for c in self.candidates if c.vec_sim is not None]
        return max(sims) if sims else None


def score(candidates: list[Candidate], *, rrf_k: int, w_engagement: float, w_material_attachment: float) -> None:
    max_eng = max((c.engagement for c in candidates), default=0)
    for c in candidates:
        c.rrf = sum(1.0 / (rrf_k + rank) for rank in (c.vec_rank, c.kw_rank) if rank is not None)
        eng = math.log1p(c.engagement) / math.log1p(max_eng) if max_eng > 0 else 0.0
        is_material_file = c.post_type == "MATERIAL" and c.source_type == "ATTACHMENT"
        c.final = c.rrf * (1 + w_engagement * eng + (w_material_attachment if is_material_file else 0.0))


def fuse(candidates: list[Candidate], *, rrf_k: int, w_engagement: float, w_material_attachment: float,
         max_chunks_per_doc: int) -> list[RankedSource]:
    score(candidates, rrf_k=rrf_k, w_engagement=w_engagement, w_material_attachment=w_material_attachment)
    ordered = sorted(candidates, key=lambda c: (-c.final, c.chunk_id))

    # Kết quả tốt nhất của từng nhánh (top-1 vector, top-1 keyword) luôn được giữ, kể cả khi document đã đủ
    # max_chunks_per_doc: câu hỏi tiếng Việt trên slide tiếng Anh thường chỉ trùng từ khóa chung (vd "hdfs"),
    # RRF đẩy các chunk chứa từ đó lên trên và giới hạn per-doc có thể loại mất chunk vector khớp nhất.
    pinned = {c.chunk_id for c in candidates if c.vec_rank == 1 or c.kw_rank == 1}
    per_doc: dict[int, list[Candidate]] = {}
    kept: list[Candidate] = []
    for c in ordered:
        bucket = per_doc.setdefault(c.document_id, [])
        if len(bucket) >= max_chunks_per_doc and c.chunk_id not in pinned:
            continue
        bucket.append(c)
        kept.append(c)

    # gộp các chunk liền nhau (chunk_index liên tiếp) của cùng document thành một nguồn
    sources: list[RankedSource] = []
    by_doc_source: dict[int, list[RankedSource]] = {}
    for c in kept:
        merged = False
        for source in by_doc_source.get(c.document_id, []):
            indexes = {x.chunk_index for x in source.candidates}
            if c.chunk_index - 1 in indexes or c.chunk_index + 1 in indexes:
                source.candidates.append(c)
                source.final = max(source.final, c.final)
                merged = True
                break
        if not merged:
            source = RankedSource(candidates=[c], final=c.final)
            sources.append(source)
            by_doc_source.setdefault(c.document_id, []).append(source)
    return sorted(sources, key=lambda s: -s.final)


def has_enough_relevance(candidates: list[Candidate], min_sim: float) -> bool:
    """Ngưỡng NO_ANSWER (plan §5.2 bước ⑭): không có vector hit đủ gần VÀ không có keyword hit → bỏ qua LLM."""
    best = max((c.vec_sim for c in candidates if c.vec_sim is not None), default=None)
    has_kw = any(c.kw_rank is not None for c in candidates)
    return (best is not None and best >= min_sim) or has_kw
