"""Đọc TRẠNG THÁI HIỆN TẠI của bài viết / bình luận / tệp đính kèm (plan §6.2: state-based, không tin payload).

Chỉ đọc các cột cần thiết; KHÔNG đọc email/password của user (plan §6.5).
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

FILES_PREFIX = "/api/files/"


class AttachmentNotFound(Exception):
    pass


@dataclass
class PostRecord:
    id: int
    content: str | None
    file_url: str | None
    file_name: str | None
    file_type: str | None
    post_type: str | None
    author_id: int
    author_name: str
    group_id: int | None
    group_name: str | None
    subject_id: int | None
    subject_name: str | None
    created_at: datetime | None


@dataclass
class CommentRecord:
    id: int
    content: str
    post_id: int
    author_id: int
    author_name: str
    created_at: datetime | None


_POST_SQL = text("""
    SELECT p.id, p.content, p.file_url, p.file_name, p.file_type, p.type AS post_type,
           p.user_id AS author_id, u.full_name AS author_name,
           p.group_id, g.name AS group_name, p.subject_id, s.name AS subject_name, p.created_at
    FROM public.posts p
    JOIN public.users u ON u.id = p.user_id
    LEFT JOIN public.groups g ON g.id = p.group_id
    LEFT JOIN public.subjects s ON s.id = p.subject_id
    WHERE p.id = :post_id
""")

_COMMENT_SQL = text("""
    SELECT c.id, c.content, c.post_id, c.user_id AS author_id, u.full_name AS author_name, c.created_at
    FROM public.comments c
    JOIN public.users u ON u.id = c.user_id
    WHERE c.id = :comment_id
""")


async def load_post(conn: AsyncConnection, post_id: int) -> PostRecord | None:
    row = (await conn.execute(_POST_SQL, {"post_id": post_id})).mappings().first()
    return PostRecord(**row) if row else None


async def load_comment(conn: AsyncConnection, comment_id: int) -> CommentRecord | None:
    row = (await conn.execute(_COMMENT_SQL, {"comment_id": comment_id})).mappings().first()
    return CommentRecord(**row) if row else None


async def list_comment_ids(conn: AsyncConnection, post_id: int) -> list[int]:
    rows = await conn.execute(text("SELECT id FROM public.comments WHERE post_id = :pid ORDER BY id"),
                              {"pid": post_id})
    return [r[0] for r in rows]


def load_attachment(file_url: str, uploads_dir: Path) -> bytes:
    """Đọc bytes của tệp đính kèm: '/api/files/<uuid>.<ext>' (FileStorageService) hoặc data-URL base64 cũ."""
    if file_url.startswith(FILES_PREFIX):
        stored_name = file_url.removeprefix(FILES_PREFIX)
        root = uploads_dir.resolve()
        target = (root / stored_name).resolve()
        # chống path traversal: file phải nằm ngay trong thư mục uploads
        if target.parent != root or not target.is_file():
            raise AttachmentNotFound(f"không tìm thấy tệp '{stored_name}' trong {root}")
        return target.read_bytes()
    if file_url.startswith("data:"):
        try:
            _, encoded = file_url.split(",", 1)
            return base64.b64decode(encoded, validate=False)
        except (ValueError, binascii.Error) as error:
            raise AttachmentNotFound(f"data-URL không hợp lệ: {error}") from error
    raise AttachmentNotFound(f"không đọc được fileUrl dạng '{file_url[:40]}'")
