"""Khai báo CHỈ ĐỌC các bảng của Spring (schema public). Chỉ liệt kê cột rag-service cần.

Tên cột theo naming mặc định của Hibernate (camelCase → snake_case).
rag-service kết nối bằng role `rag_service` – chỉ có quyền SELECT trên public.*
(+ UPDATE vài cột của rag_outbox khi Spring tạo bảng này ở giai đoạn 0).
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Column, DateTime, Integer, MetaData, String, Table, Text
from sqlalchemy.dialects.postgresql import JSONB

public_metadata = MetaData(schema="public")

users = Table(
    "users", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("full_name", String(50)),
    # KHÔNG khai báo email/password – rag-service không được dùng (§6.5)
)

subjects = Table(
    "subjects", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("name", String(255)),
    Column("code", String(80)),
)

groups = Table(
    "groups", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("name", String(100)),
    Column("subject_id", BigInteger),
)

group_members = Table(
    "group_members", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("user_id", BigInteger),
    Column("group_id", BigInteger),
    Column("role", String(15)),
    Column("membership_status", String(15)),
)

posts = Table(
    "posts", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("content", Text),
    Column("file_url", Text),
    Column("file_name", Text),
    Column("file_type", Text),
    Column("type", String(20)),
    Column("user_id", BigInteger),
    Column("group_id", BigInteger),
    Column("subject_id", BigInteger),
    Column("created_at", DateTime),
)

comments = Table(
    "comments", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("content", Text),
    Column("post_id", BigInteger),
    Column("user_id", BigInteger),
    Column("created_at", DateTime),
)

reactions = Table(
    "reactions", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("post_id", BigInteger),
    Column("user_id", BigInteger),
)

bookmarks = Table(
    "bookmarks", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("post_id", BigInteger),
    Column("user_id", BigInteger),
)

# Spring sẽ tạo bảng này ở giai đoạn 0 (entity RagOutboxEvent, §7.1).
rag_outbox = Table(
    "rag_outbox", public_metadata,
    Column("id", BigInteger, primary_key=True),
    Column("event_type", String(40)),
    Column("aggregate_id", BigInteger),
    Column("payload", JSONB),
    Column("created_at", DateTime),
    Column("processed_at", DateTime),
    Column("attempts", Integer),
    Column("next_attempt_at", DateTime),
    Column("last_error", Text),
    Column("status", String(10)),
)

__all__ = [
    "public_metadata", "users", "subjects", "groups", "group_members", "posts", "comments",
    "reactions", "bookmarks", "rag_outbox",
]
