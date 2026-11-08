"""Hybrid search: vector (pgvector, cosine) + keyword (tsvector, bỏ dấu) trong MỘT câu SQL (plan §8.2).

An toàn quyền (plan §12.1):
  S1 – lọc `group_id = ANY(:allowed)` NGAY TRONG SQL của cả hai nhánh tìm kiếm;
  S3 – JOIN public.posts / public.comments: nội dung đã xóa không bao giờ được trả về,
       kể cả khi outbox chưa kịp cập nhật chỉ mục.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

_SEARCH_SQL = text("""
WITH base AS (
  SELECT c.id, c.document_id, c.embedding, c.tsv
  FROM rag.chunks c
  JOIN public.posts p ON p.id = c.post_id AND p.group_id = c.group_id
  LEFT JOIN public.comments cm ON cm.id = c.comment_id
  WHERE c.group_id = ANY(:allowed)
    AND (c.comment_id IS NULL OR cm.id IS NOT NULL)
    AND (CAST(:subject_id AS BIGINT) IS NULL OR c.subject_id = CAST(:subject_id AS BIGINT))
),
vec AS (
  SELECT id, 1 - (embedding <=> CAST(:q_vec AS vector)) AS sim,
         ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:q_vec AS vector)) AS rnk
  FROM base
  WHERE CAST(:q_vec AS TEXT) IS NOT NULL
  ORDER BY embedding <=> CAST(:q_vec AS vector)
  LIMIT :k_vec
),
kw AS (
  SELECT id, ts_rank_cd(tsv, q) AS score,
         ROW_NUMBER() OVER (ORDER BY ts_rank_cd(tsv, q) DESC, id) AS rnk
  FROM base, to_tsquery('simple', COALESCE(CAST(:q_tsquery AS TEXT), '')) AS q
  WHERE CAST(:q_tsquery AS TEXT) IS NOT NULL AND tsv @@ q
  ORDER BY score DESC, id
  LIMIT :k_kw
),
hits AS (
  SELECT COALESCE(v.id, k.id) AS chunk_id, v.sim AS vec_sim, v.rnk AS vec_rank, k.score AS kw_score,
         k.rnk AS kw_rank
  FROM vec v FULL OUTER JOIN kw k ON v.id = k.id
)
SELECT h.chunk_id, h.vec_sim, h.vec_rank, h.kw_score, h.kw_rank,
       c.document_id, c.source_type, c.post_id, c.comment_id, c.group_id, c.subject_id, c.post_type,
       c.chunk_index, c.page_from, c.page_to, c.content, c.token_count,
       d.file_name, d.source_created_at AS created_at,
       g.name AS group_name, s.name AS subject_name, u.full_name AS author_name
FROM hits h
JOIN rag.chunks c ON c.id = h.chunk_id
JOIN rag.documents d ON d.id = c.document_id
JOIN public.groups g ON g.id = c.group_id
LEFT JOIN public.subjects s ON s.id = c.subject_id
LEFT JOIN public.users u ON u.id = d.author_id
""")

_ENGAGEMENT_SQL = text("""
SELECT p.id AS post_id,
       (SELECT COUNT(*) FROM public.reactions r WHERE r.post_id = p.id) AS reactions,
       (SELECT COUNT(*) FROM public.comments c WHERE c.post_id = p.id) AS comments,
       (SELECT COUNT(*) FROM public.bookmarks b WHERE b.post_id = p.id) AS bookmarks
FROM public.posts p WHERE p.id = ANY(:post_ids)
""")


@dataclass
class Candidate:
    chunk_id: int
    document_id: int
    source_type: str
    post_id: int
    comment_id: int | None
    group_id: int
    subject_id: int | None
    post_type: str | None
    chunk_index: int
    page_from: int | None
    page_to: int | None
    content: str
    token_count: int
    file_name: str | None
    created_at: datetime | None
    group_name: str
    subject_name: str | None
    author_name: str | None
    vec_sim: float | None = None
    vec_rank: int | None = None
    kw_score: float | None = None
    kw_rank: int | None = None
    engagement: int = 0
    rrf: float = 0.0
    final: float = 0.0


def vector_literal(vector: list[float] | None) -> str | None:
    return None if vector is None else "[" + ",".join(f"{x:.7f}" for x in vector) + "]"


async def hybrid_search(conn: AsyncConnection, *, allowed_group_ids: list[int], query_vector: list[float] | None,
                        tsquery: str | None, subject_id: int | None, k_vec: int, k_kw: int) -> list[Candidate]:
    if not allowed_group_ids or (query_vector is None and tsquery is None):
        return []
    # pgvector ≥ 0.8: HNSW tiếp tục quét khi bộ lọc loại bớt kết quả (plan §8.2 lưu ý HNSW + filter).
    await conn.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    await conn.execute(text("SET LOCAL hnsw.ef_search = 100"))
    rows = await conn.execute(_SEARCH_SQL, {
        "allowed": allowed_group_ids, "q_vec": vector_literal(query_vector), "q_tsquery": tsquery,
        "subject_id": subject_id, "k_vec": k_vec, "k_kw": k_kw,
    })
    candidates = [Candidate(**row) for row in rows.mappings()]
    if candidates:
        post_ids = sorted({c.post_id for c in candidates})
        counts = {r["post_id"]: r for r in (await conn.execute(_ENGAGEMENT_SQL, {"post_ids": post_ids})).mappings()}
        for candidate in candidates:
            row = counts.get(candidate.post_id)
            if row:
                candidate.engagement = int(row["reactions"]) + int(row["comments"]) + 2 * int(row["bookmarks"])
    return candidates
