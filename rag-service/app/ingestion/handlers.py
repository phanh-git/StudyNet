"""Ánh xạ event outbox → thao tác indexer (plan §6.2). Mọi handler idempotent, đọc trạng thái hiện tại từ DB."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncConnection

from app.ingestion.indexer import Indexer, IndexResult


class UnknownEventError(Exception):
    pass


async def handle_event(conn: AsyncConnection, indexer: Indexer, event_type: str, aggregate_id: int,
                       payload: dict) -> IndexResult:
    if event_type == "POST_UPSERTED":
        return await indexer.index_post(conn, int(payload.get("postId", aggregate_id)))
    if event_type == "POST_DELETED":
        return await indexer.delete_post(conn, int(payload.get("postId", aggregate_id)))
    if event_type == "COMMENT_UPSERTED":
        return await indexer.index_comment(conn, int(payload.get("commentId", aggregate_id)))
    if event_type == "COMMENT_DELETED":
        return await indexer.delete_comment(conn, int(payload.get("commentId", aggregate_id)))
    if event_type == "GROUP_DELETED":
        return await indexer.delete_group(conn, int(payload.get("groupId", aggregate_id)),
                                          [int(p) for p in payload.get("postIds", [])])
    raise UnknownEventError(f"event_type không hỗ trợ: {event_type}")
