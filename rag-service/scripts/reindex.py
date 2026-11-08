"""Index lại có chủ đích (plan §11.6).

    python -m scripts.reindex --failed          # chạy lại các tài liệu FAILED (vd: sau khi sửa extractor)
    python -m scripts.reindex --post 42 --force # ép index lại 1 bài (bỏ qua content_hash)
    python -m scripts.reindex --group 21
    python -m scripts.reindex --all --force     # ép index lại toàn bộ (vd: đổi model embedding)

Script chỉ đưa event vào outbox; chạy `python -m app.ingestion.worker --once` (hoặc worker thường trực) để xử lý.
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import text

from app.config import get_settings
from app.db.engine import build_engine

_ENQUEUE = text("""
    INSERT INTO public.rag_outbox (event_type, aggregate_id, payload, created_at, attempts, status)
    SELECT 'POST_UPSERTED', p.id, jsonb_build_object('postId', p.id), now(), 0, 'PENDING'
    FROM public.posts p WHERE p.id = ANY(:ids)
""")


async def main() -> None:
    parser = argparse.ArgumentParser()
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--failed", action="store_true")
    target.add_argument("--post", type=int)
    target.add_argument("--group", type=int)
    target.add_argument("--all", action="store_true")
    parser.add_argument("--force", action="store_true", help="xóa content_hash để bắt buộc embed lại")
    args = parser.parse_args()

    engine = build_engine(get_settings())
    async with engine.begin() as conn:
        if args.failed:
            sql, params = "SELECT DISTINCT post_id FROM rag.documents WHERE status = 'FAILED'", {}
        elif args.post:
            sql, params = "SELECT id FROM public.posts WHERE id = :v", {"v": args.post}
        elif args.group:
            sql, params = "SELECT id FROM public.posts WHERE group_id = :v", {"v": args.group}
        else:
            sql, params = "SELECT id FROM public.posts WHERE group_id IS NOT NULL", {}
        post_ids = [r[0] for r in await conn.execute(text(sql), params)]
        if args.force or args.failed:
            await conn.execute(text("UPDATE rag.documents SET content_hash = '' WHERE post_id = ANY(:ids)"),
                               {"ids": post_ids})
        if post_ids:
            await conn.execute(_ENQUEUE, {"ids": post_ids})
    await engine.dispose()
    print(f"Đã đưa {len(post_ids)} bài viết vào outbox để index lại")


if __name__ == "__main__":
    asyncio.run(main())
