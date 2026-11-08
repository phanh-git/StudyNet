"""Index một bài viết / bình luận / tệp đính kèm vào rag.documents + rag.chunks (plan §6.3).

    load source → (extract) → chunk → build embed_text (header ngữ cảnh + nội dung)
      → so content_hash: không đổi → bỏ qua
      → embed theo batch → thay toàn bộ chunk của document (cùng transaction với việc đánh dấu outbox)

Lỗi provider (embedding) được ném ra để outbox retry với backoff. Lỗi tài liệu (file hỏng, không đọc được)
→ documents.status = FAILED, KHÔNG retry vô hạn (plan §11.6).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, insert, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.models_rag import Chunk
from app.embedding.base import Embedder
from app.ingestion.chunker import TextChunk, chunk_comment, chunk_document, chunk_post, is_trivial
from app.ingestion.extractors import EXTRACTOR_VERSION, extract, unsupported_reason
from app.ingestion.loaders import (
    AttachmentNotFound,
    CommentRecord,
    PostRecord,
    list_comment_ids,
    load_attachment,
    load_comment,
    load_post,
)
from app.ingestion.normalizer import normalize_for_search
from app.llm.errors import ProviderError

log = logging.getLogger(__name__)

POST_TYPE_LABELS = {
    "QUESTION": "Câu hỏi",
    "DISCUSSION": "Thảo luận",
    "MATERIAL": "Tài liệu",
    "ANNOUNCEMENT": "Thông báo",
}


@dataclass
class IndexResult:
    indexed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    deleted: int = 0

    def merge(self, other: IndexResult) -> IndexResult:
        for name in ("indexed", "unchanged", "skipped", "failed"):
            getattr(self, name).extend(getattr(other, name))
        self.deleted += other.deleted
        return self


def _fmt_date(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else ""


def _page_label(page_from: int | None, page_to: int | None) -> str:
    if page_from is None:
        return ""
    return f"Trang {page_from}" if page_from == page_to or page_to is None else f"Trang {page_from}–{page_to}"


def build_header(post: PostRecord, *, file_name: str | None = None, page_from: int | None = None,
                 page_to: int | None = None, parent_snippet: str | None = None) -> str:
    """Contextual header ghép vào embed_text (không vào content hiển thị) – plan §6.4."""
    parts = [f"Nhóm: {post.group_name or ''}"]
    if post.subject_name:
        parts.append(f"Môn: {post.subject_name}")
    parts.append(f"Loại: {POST_TYPE_LABELS.get(post.post_type or '', 'Bài viết')}")
    lines = ["[" + " | ".join(parts) + "]"]
    if file_name:
        page = _page_label(page_from, page_to)
        lines.append(f"[Tệp: {file_name}" + (f" | {page}" if page else "") + "]")
    if parent_snippet:
        lines.append(f'[Trả lời cho bài: "{parent_snippet}"]')
    return "\n".join(lines)


def _hash(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode()).hexdigest()


class Indexer:
    def __init__(self, embedder: Embedder, uploads_dir: Path) -> None:
        self.embedder = embedder
        self.uploads_dir = uploads_dir

    # ------------------------------------------------------------------ documents
    async def _find_document(self, conn: AsyncConnection, source_type: str, post_id: int,
                             comment_id: int | None):
        return (await conn.execute(text("""
            SELECT id, content_hash, status FROM rag.documents
            WHERE source_type = :st AND post_id = :pid AND comment_id IS NOT DISTINCT FROM :cid
        """), {"st": source_type, "pid": post_id, "cid": comment_id})).mappings().first()

    async def _upsert_document(self, conn: AsyncConnection, *, source_type: str, post: PostRecord,
                               comment: CommentRecord | None, content_hash: str, status: str,
                               chunk_count: int = 0, skip_reason: str | None = None,
                               error: str | None = None) -> int:
        row = await conn.execute(text("""
            INSERT INTO rag.documents (source_type, post_id, comment_id, group_id, subject_id, author_id, post_type,
                                       file_name, source_created_at, content_hash, status, skip_reason, error,
                                       chunk_count, embedding_model, indexed_at)
            VALUES (:st, :pid, :cid, :gid, :sid, :aid, :ptype, :fname, :created, :hash, :status, :skip, :error,
                    :count, :model, now())
            ON CONFLICT ON CONSTRAINT documents_source_uq DO UPDATE SET
                group_id = EXCLUDED.group_id, subject_id = EXCLUDED.subject_id, author_id = EXCLUDED.author_id,
                post_type = EXCLUDED.post_type, file_name = EXCLUDED.file_name,
                source_created_at = EXCLUDED.source_created_at, content_hash = EXCLUDED.content_hash,
                status = EXCLUDED.status, skip_reason = EXCLUDED.skip_reason, error = EXCLUDED.error,
                chunk_count = EXCLUDED.chunk_count, embedding_model = EXCLUDED.embedding_model,
                indexed_at = now()
            RETURNING id
        """), {
            "st": source_type, "pid": post.id, "cid": comment.id if comment else None, "gid": post.group_id,
            "sid": post.subject_id, "aid": comment.author_id if comment else post.author_id,
            "ptype": post.post_type, "fname": post.file_name if source_type == "ATTACHMENT" else None,
            "created": comment.created_at if comment else post.created_at, "hash": content_hash,
            "status": status, "skip": skip_reason, "error": error, "count": chunk_count,
            "model": self.embedder.model_name if status == "INDEXED" else None,
        })
        return row.scalar_one()

    async def _replace_chunks(self, conn: AsyncConnection, document_id: int, *, source_type: str,
                              post: PostRecord, comment: CommentRecord | None, chunks: list[TextChunk],
                              embed_texts: list[str]) -> None:
        vectors = await self.embedder.embed(embed_texts)
        await conn.execute(delete(Chunk.__table__).where(Chunk.__table__.c.document_id == document_id))
        await conn.execute(insert(Chunk.__table__), [
            {
                "document_id": document_id, "source_type": source_type, "post_id": post.id,
                "comment_id": comment.id if comment else None, "group_id": post.group_id,
                "subject_id": post.subject_id, "post_type": post.post_type, "chunk_index": i,
                "page_from": chunk.page_from, "page_to": chunk.page_to, "content": chunk.content,
                "embed_text": embed_text, "content_norm": normalize_for_search(chunk.content),
                "token_count": chunk.token_count, "embedding": vector,
                "embedding_model": self.embedder.model_name,
            }
            for i, (chunk, embed_text, vector) in enumerate(zip(chunks, embed_texts, vectors, strict=True))
        ])

    async def _delete_document(self, conn: AsyncConnection, source_type: str, post_id: int,
                               comment_id: int | None) -> int:
        result = await conn.execute(text("""
            DELETE FROM rag.documents
            WHERE source_type = :st AND post_id = :pid AND comment_id IS NOT DISTINCT FROM :cid
        """), {"st": source_type, "pid": post_id, "cid": comment_id})
        return result.rowcount or 0

    async def _index_chunks(self, conn: AsyncConnection, *, label: str, source_type: str, post: PostRecord,
                            comment: CommentRecord | None, chunks: list[TextChunk], embed_texts: list[str],
                            content_hash: str, result: IndexResult) -> None:
        existing = await self._find_document(conn, source_type, post.id, comment.id if comment else None)
        if existing and existing["content_hash"] == content_hash and existing["status"] == "INDEXED":
            result.unchanged.append(label)
            return
        document_id = await self._upsert_document(conn, source_type=source_type, post=post, comment=comment,
                                                  content_hash=content_hash, status="INDEXED",
                                                  chunk_count=len(chunks))
        await self._replace_chunks(conn, document_id, source_type=source_type, post=post, comment=comment,
                                   chunks=chunks, embed_texts=embed_texts)
        result.indexed.append(f"{label} ({len(chunks)} chunk)")

    async def _mark(self, conn: AsyncConnection, *, status: str, source_type: str, post: PostRecord,
                    comment: CommentRecord | None, content_hash: str, reason: str, label: str,
                    result: IndexResult) -> None:
        document_id = await self._upsert_document(
            conn, source_type=source_type, post=post, comment=comment, content_hash=content_hash, status=status,
            skip_reason=reason if status == "SKIPPED" else None, error=reason if status == "FAILED" else None,
        )
        await conn.execute(delete(Chunk.__table__).where(Chunk.__table__.c.document_id == document_id))
        (result.skipped if status == "SKIPPED" else result.failed).append(f"{label}: {reason}")

    # ------------------------------------------------------------------ public API
    async def delete_post(self, conn: AsyncConnection, post_id: int) -> IndexResult:
        result = await conn.execute(text("DELETE FROM rag.documents WHERE post_id = :pid"), {"pid": post_id})
        return IndexResult(deleted=result.rowcount or 0)

    async def delete_comment(self, conn: AsyncConnection, comment_id: int) -> IndexResult:
        result = await conn.execute(text("DELETE FROM rag.documents WHERE comment_id = :cid"), {"cid": comment_id})
        return IndexResult(deleted=result.rowcount or 0)

    async def delete_group(self, conn: AsyncConnection, group_id: int, post_ids: list[int]) -> IndexResult:
        result = await conn.execute(
            text("DELETE FROM rag.documents WHERE group_id = :gid OR post_id = ANY(:pids)"),
            {"gid": group_id, "pids": list(post_ids)},
        )
        return IndexResult(deleted=result.rowcount or 0)

    async def index_post(self, conn: AsyncConnection, post_id: int, *, with_comments: bool = False) -> IndexResult:
        result = IndexResult()
        post = await load_post(conn, post_id)
        if post is None or post.group_id is None:
            # bài đã xóa hoặc bài cá nhân (không thuộc nhóm) → không có trong chỉ mục
            return await self.delete_post(conn, post_id)

        await self._index_post_body(conn, post, result)
        await self._index_attachment(conn, post, result)
        if with_comments:
            for comment_id in await list_comment_ids(conn, post_id):
                result.merge(await self.index_comment(conn, comment_id))
        return result

    async def _index_post_body(self, conn: AsyncConnection, post: PostRecord, result: IndexResult) -> None:
        label = f"post#{post.id}"
        if is_trivial(post.content):
            result.deleted += await self._delete_document(conn, "POST", post.id, None)
            return
        header = build_header(post)
        chunks = chunk_post(post.content or "")
        embed_texts = [f"{header}\n{c.content}" for c in chunks]
        content_hash = _hash("POST", self.embedder.model_name, self.embedder.dims, embed_texts,
                             post.post_type, post.subject_id, post.author_name, post.created_at)
        await self._index_chunks(conn, label=label, source_type="POST", post=post, comment=None,
                                 chunks=chunks, embed_texts=embed_texts, content_hash=content_hash, result=result)

    async def _index_attachment(self, conn: AsyncConnection, post: PostRecord, result: IndexResult) -> None:
        label = f"post#{post.id}/{post.file_name or 'file'}"
        if not post.file_url:
            result.deleted += await self._delete_document(conn, "ATTACHMENT", post.id, None)
            return
        file_name = post.file_name or "tệp đính kèm"
        reason = unsupported_reason(file_name, post.file_type)
        if reason:
            await self._mark(conn, status="SKIPPED", source_type="ATTACHMENT", post=post, comment=None,
                             content_hash=_hash("SKIP", post.file_url), reason=reason, label=label, result=result)
            return
        try:
            data = await asyncio.to_thread(load_attachment, post.file_url, self.uploads_dir)
        except AttachmentNotFound as error:
            await self._mark(conn, status="FAILED", source_type="ATTACHMENT", post=post, comment=None,
                             content_hash=_hash("MISSING", post.file_url), reason=str(error), label=label,
                             result=result)
            return

        content_hash = _hash("ATTACHMENT", EXTRACTOR_VERSION, self.embedder.model_name, self.embedder.dims,
                             hashlib.sha256(data).hexdigest(), file_name, post.group_name, post.subject_name,
                             post.post_type)
        existing = await self._find_document(conn, "ATTACHMENT", post.id, None)
        if existing and existing["content_hash"] == content_hash and existing["status"] in ("INDEXED", "SKIPPED"):
            result.unchanged.append(label)
            return

        try:
            document = await asyncio.to_thread(extract, data, file_name)
        except Exception as error:  # file hỏng / parser lỗi → FAILED, không retry vô hạn
            log.exception("Trích xuất %s lỗi", label)
            await self._mark(conn, status="FAILED", source_type="ATTACHMENT", post=post, comment=None,
                             content_hash=content_hash, reason=f"lỗi trích xuất: {error}", label=label,
                             result=result)
            return
        if document.skip_reason:
            await self._mark(conn, status="SKIPPED", source_type="ATTACHMENT", post=post, comment=None,
                             content_hash=content_hash, reason=document.skip_reason, label=label, result=result)
            return

        chunks = chunk_document(document)
        embed_texts = [
            f"{build_header(post, file_name=file_name, page_from=c.page_from, page_to=c.page_to)}\n{c.content}"
            for c in chunks
        ]
        await self._index_chunks(conn, label=label, source_type="ATTACHMENT", post=post, comment=None,
                                 chunks=chunks, embed_texts=embed_texts, content_hash=content_hash, result=result)

    async def index_comment(self, conn: AsyncConnection, comment_id: int) -> IndexResult:
        result = IndexResult()
        comment = await load_comment(conn, comment_id)
        if comment is None:
            return await self.delete_comment(conn, comment_id)
        post = await load_post(conn, comment.post_id)
        if post is None or post.group_id is None or is_trivial(comment.content):
            return await self.delete_comment(conn, comment_id)

        snippet = (post.content or post.file_name or "").strip().replace("\n", " ")[:200]
        header = build_header(post, parent_snippet=snippet)
        chunks = chunk_comment(comment.content)
        embed_texts = [f"{header}\n{c.content}" for c in chunks]
        content_hash = _hash("COMMENT", self.embedder.model_name, self.embedder.dims, embed_texts,
                             comment.author_name, comment.created_at)
        await self._index_chunks(conn, label=f"comment#{comment.id}", source_type="COMMENT", post=post,
                                 comment=comment, chunks=chunks, embed_texts=embed_texts,
                                 content_hash=content_hash, result=result)
        return result


__all__ = ["Indexer", "IndexResult", "ProviderError", "build_header"]
