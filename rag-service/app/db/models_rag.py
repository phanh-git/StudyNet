"""ORM cho schema `rag` (rag-service sở hữu). Phải khớp với alembic/versions/*.

Spring KHÔNG đọc/ghi các bảng này.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

RAG_SCHEMA = "rag"
SCHEMA_EMBEDDING_DIMS = 1536   # phương án A – đổi số này = migration mới + reindex toàn bộ


class Base(DeclarativeBase):
    pass


class Document(Base):
    """Một đơn vị nguồn: bài viết, bình luận, hoặc tệp đính kèm của bài."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("source_type IN ('POST','COMMENT','ATTACHMENT')", name="documents_source_type_chk"),
        CheckConstraint("status IN ('PENDING','INDEXED','SKIPPED','FAILED')", name="documents_status_chk"),
        {"schema": RAG_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_type: Mapped[str] = mapped_column(String(12))
    post_id: Mapped[int] = mapped_column(BigInteger)
    comment_id: Mapped[int | None] = mapped_column(BigInteger)
    group_id: Mapped[int] = mapped_column(BigInteger)
    subject_id: Mapped[int | None] = mapped_column(BigInteger)
    author_id: Mapped[int] = mapped_column(BigInteger)
    post_type: Mapped[str | None] = mapped_column(String(20))
    file_name: Mapped[str | None] = mapped_column(Text)
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime)
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    skip_reason: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_model: Mapped[str | None] = mapped_column(String(60))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = {"schema": RAG_SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey(f"{RAG_SCHEMA}.documents.id", ondelete="CASCADE"))
    # denormalize để lọc nhanh
    source_type: Mapped[str] = mapped_column(String(12))
    post_id: Mapped[int] = mapped_column(BigInteger)
    comment_id: Mapped[int | None] = mapped_column(BigInteger)
    group_id: Mapped[int] = mapped_column(BigInteger)
    subject_id: Mapped[int | None] = mapped_column(BigInteger)
    post_type: Mapped[str | None] = mapped_column(String(20))
    chunk_index: Mapped[int] = mapped_column(Integer)
    page_from: Mapped[int | None] = mapped_column(Integer)
    page_to: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)        # hiển thị / đưa vào context
    embed_text: Mapped[str] = mapped_column(Text)     # header + content
    content_norm: Mapped[str] = mapped_column(Text)   # lower + bỏ dấu, cho keyword search
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed("to_tsvector('simple', content_norm)", persisted=True))
    token_count: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list[float]] = mapped_column(Vector(SCHEMA_EMBEDDING_DIMS))
    embedding_model: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        CheckConstraint("scope_type IN ('GROUP','ALL')", name="chat_sessions_scope_chk"),
        {"schema": RAG_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    scope_type: Mapped[str] = mapped_column(String(6))
    scope_group_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)


class ChatMessageRow(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant')", name="chat_messages_role_chk"),
        {"schema": RAG_SCHEMA},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey(f"{RAG_SCHEMA}.chat_sessions.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    client_message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # assistant message → id của user message mà nó trả lời (idempotency theo clientMessageId)
    reply_to_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{RAG_SCHEMA}.chat_messages.id", ondelete="CASCADE")
    )
    content: Mapped[str] = mapped_column(Text)
    standalone_question: Mapped[str | None] = mapped_column(Text)
    subject_filter_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))   # OK | NO_ANSWER | SOURCES_ONLY | ERROR | PENDING
    citations: Mapped[list | None] = mapped_column(JSONB)
    unverified: Mapped[bool] = mapped_column(Boolean, default=False)
    suggest_post_question: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AnswerTrace(Base):
    __tablename__ = "answer_traces"
    __table_args__ = {"schema": RAG_SCHEMA}

    message_id: Mapped[int] = mapped_column(
        ForeignKey(f"{RAG_SCHEMA}.chat_messages.id", ondelete="CASCADE"), primary_key=True
    )
    request_id: Mapped[str | None] = mapped_column(String(64))
    retrieved: Mapped[list | None] = mapped_column(JSONB)
    prompt_id: Mapped[str | None] = mapped_column(String(60))
    prompt_version: Mapped[str | None] = mapped_column(String(20))
    llm_provider: Mapped[str | None] = mapped_column(String(20))
    llm_model: Mapped[str | None] = mapped_column(String(60))
    attempts: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChatFeedback(Base):
    """Tạo sẵn cho KB5 (chưa dùng trong phạm vi KB2/KB3)."""

    __tablename__ = "chat_feedback"
    __table_args__ = {"schema": RAG_SCHEMA}

    message_id: Mapped[int] = mapped_column(
        ForeignKey(f"{RAG_SCHEMA}.chat_messages.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(BigInteger)
    rating: Mapped[int] = mapped_column(SmallInteger)
    reason: Mapped[str | None] = mapped_column(String(40))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
