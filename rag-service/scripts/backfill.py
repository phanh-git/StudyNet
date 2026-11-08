"""Đẩy toàn bộ bài viết (thuộc nhóm) và bình luận hiện có vào outbox dưới dạng *_UPSERTED (plan §6.2).

Dùng khi khởi tạo lần đầu (dữ liệu seed được Spring ghi thẳng vào DB, không qua FeedService nên không
có event) hoặc sau khi đổi model embedding. Worker sẽ xử lý; nội dung không đổi được bỏ qua nhờ content_hash.

    python -m scripts.backfill            # rồi chạy: python -m app.ingestion.worker --once
"""

from __future__ import annotations

import asyncio

from sqlalchemy import text

from app.config import get_settings
from app.db.engine import build_engine


async def main() -> None:
    engine = build_engine(get_settings())
    async with engine.begin() as conn:
        posts = await conn.execute(text("""
            INSERT INTO public.rag_outbox (event_type, aggregate_id, payload, created_at, attempts, status)
            SELECT 'POST_UPSERTED', p.id, jsonb_build_object('postId', p.id), now(), 0, 'PENDING'
            FROM public.posts p WHERE p.group_id IS NOT NULL ORDER BY p.id
        """))
        comments = await conn.execute(text("""
            INSERT INTO public.rag_outbox (event_type, aggregate_id, payload, created_at, attempts, status)
            SELECT 'COMMENT_UPSERTED', c.id, jsonb_build_object('commentId', c.id, 'postId', c.post_id), now(), 0,
                   'PENDING'
            FROM public.comments c JOIN public.posts p ON p.id = c.post_id
            WHERE p.group_id IS NOT NULL ORDER BY c.id
        """))
    await engine.dispose()
    print(f"Đã đưa vào outbox: {posts.rowcount} bài viết, {comments.rowcount} bình luận")


if __name__ == "__main__":
    asyncio.run(main())
