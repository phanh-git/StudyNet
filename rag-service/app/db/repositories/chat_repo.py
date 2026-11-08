"""Truy cập rag.chat_sessions / rag.chat_messages / rag.answer_traces."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

SESSION_COLUMNS = """
    s.id, s.user_id, s.scope_type, s.scope_group_id, g.name AS group_name, s.title, s.created_at, s.updated_at
"""
MESSAGE_COLUMNS = """
    id, session_id, role, client_message_id, reply_to_id, content, standalone_question, subject_filter_id, status,
    citations, unverified, suggest_post_question, error_code, created_at
"""


async def create_session(conn: AsyncConnection, *, user_id: int, scope_type: str,
                         scope_group_id: int | None) -> dict:
    new_id = (await conn.execute(text("""
        INSERT INTO rag.chat_sessions (user_id, scope_type, scope_group_id) VALUES (:uid, :st, :gid) RETURNING id
    """), {"uid": user_id, "st": scope_type, "gid": scope_group_id})).scalar_one()
    return await get_session(conn, new_id, user_id)


async def get_session(conn: AsyncConnection, session_id: int, user_id: int) -> dict | None:
    row = (await conn.execute(text(f"""
        SELECT {SESSION_COLUMNS} FROM rag.chat_sessions s LEFT JOIN public.groups g ON g.id = s.scope_group_id
        WHERE s.id = :sid AND s.user_id = :uid AND s.deleted_at IS NULL
    """), {"sid": session_id, "uid": user_id})).mappings().first()
    return dict(row) if row else None


async def list_sessions(conn: AsyncConnection, *, user_id: int, scope_type: str | None, group_id: int | None,
                        before_id: int | None, limit: int) -> list[dict]:
    rows = await conn.execute(text(f"""
        SELECT {SESSION_COLUMNS} FROM rag.chat_sessions s LEFT JOIN public.groups g ON g.id = s.scope_group_id
        WHERE s.user_id = :uid AND s.deleted_at IS NULL
          AND (CAST(:st AS TEXT) IS NULL OR s.scope_type = CAST(:st AS TEXT))
          AND (CAST(:gid AS BIGINT) IS NULL OR s.scope_group_id = CAST(:gid AS BIGINT))
          AND (CAST(:before AS BIGINT) IS NULL OR s.id < CAST(:before AS BIGINT))
        ORDER BY s.updated_at DESC, s.id DESC
        LIMIT :limit
    """), {"uid": user_id, "st": scope_type, "gid": group_id, "before": before_id, "limit": limit})
    return [dict(r) for r in rows.mappings()]


async def soft_delete_session(conn: AsyncConnection, session_id: int, user_id: int) -> bool:
    result = await conn.execute(text("""
        UPDATE rag.chat_sessions SET deleted_at = now() WHERE id = :sid AND user_id = :uid AND deleted_at IS NULL
    """), {"sid": session_id, "uid": user_id})
    return (result.rowcount or 0) > 0


async def touch_session(conn: AsyncConnection, session_id: int, title_if_empty: str) -> None:
    await conn.execute(text("""
        UPDATE rag.chat_sessions SET updated_at = now(), title = COALESCE(title, :title) WHERE id = :sid
    """), {"sid": session_id, "title": title_if_empty[:120]})


async def list_messages(conn: AsyncConnection, session_id: int, *, before_id: int | None, limit: int) -> list[dict]:
    rows = await conn.execute(text(f"""
        SELECT {MESSAGE_COLUMNS} FROM rag.chat_messages
        WHERE session_id = :sid AND (CAST(:before AS BIGINT) IS NULL OR id < CAST(:before AS BIGINT))
        ORDER BY id DESC LIMIT :limit
    """), {"sid": session_id, "before": before_id, "limit": limit})
    return [dict(r) for r in reversed(rows.mappings().all())]


async def recent_history(conn: AsyncConnection, session_id: int, *, before_id: int, turns: int) -> list[dict]:
    """Các message OK/NO_ANSWER gần nhất trước message hiện tại (plan §5.2 bước ⑨)."""
    rows = await conn.execute(text("""
        SELECT role, content FROM rag.chat_messages
        WHERE session_id = :sid AND id < :before AND status IN ('OK', 'NO_ANSWER')
        ORDER BY id DESC LIMIT :limit
    """), {"sid": session_id, "before": before_id, "limit": turns})
    return [dict(r) for r in reversed(rows.mappings().all())]


async def find_by_client_id(conn: AsyncConnection, session_id: int, client_message_id: uuid.UUID) -> dict | None:
    row = (await conn.execute(text(f"""
        SELECT {MESSAGE_COLUMNS} FROM rag.chat_messages
        WHERE session_id = :sid AND client_message_id = :cid AND role = 'user'
    """), {"sid": session_id, "cid": client_message_id})).mappings().first()
    return dict(row) if row else None


async def find_reply(conn: AsyncConnection, user_message_id: int) -> dict | None:
    row = (await conn.execute(text(f"""
        SELECT {MESSAGE_COLUMNS} FROM rag.chat_messages
        WHERE reply_to_id = :mid AND role = 'assistant' ORDER BY id DESC LIMIT 1
    """), {"mid": user_message_id})).mappings().first()
    return dict(row) if row else None


async def insert_message(conn: AsyncConnection, **values: Any) -> dict:
    values.setdefault("client_message_id", None)
    values.setdefault("reply_to_id", None)
    values.setdefault("standalone_question", None)
    values.setdefault("subject_filter_id", None)
    values.setdefault("unverified", False)
    values.setdefault("suggest_post_question", False)
    values.setdefault("error_code", None)
    citations = values.pop("citations", None)
    row = (await conn.execute(text(f"""
        INSERT INTO rag.chat_messages (session_id, role, client_message_id, reply_to_id, content, standalone_question,
                                       subject_filter_id, status, citations, unverified, suggest_post_question,
                                       error_code)
        VALUES (:session_id, :role, :client_message_id, :reply_to_id, :content, :standalone_question,
                :subject_filter_id, :status, CAST(:citations AS JSONB), :unverified, :suggest_post_question,
                :error_code)
        RETURNING {MESSAGE_COLUMNS}
    """), {**values, "citations": json.dumps(citations, ensure_ascii=False) if citations is not None else None}))
    return dict(row.mappings().one())


async def update_standalone(conn: AsyncConnection, message_id: int, standalone: str | None) -> None:
    await conn.execute(text("UPDATE rag.chat_messages SET standalone_question = :q WHERE id = :id"),
                       {"q": standalone, "id": message_id})


async def insert_trace(conn: AsyncConnection, *, message_id: int, **values: Any) -> None:
    await conn.execute(text("""
        INSERT INTO rag.answer_traces (message_id, request_id, retrieved, prompt_id, prompt_version, llm_provider,
                                       llm_model, attempts, input_tokens, output_tokens, latency_ms)
        VALUES (:message_id, :request_id, CAST(:retrieved AS JSONB), :prompt_id, :prompt_version, :llm_provider,
                :llm_model, :attempts, :input_tokens, :output_tokens, CAST(:latency_ms AS JSONB))
        ON CONFLICT (message_id) DO NOTHING
    """), {
        "message_id": message_id,
        "request_id": values.get("request_id"),
        "retrieved": json.dumps(values.get("retrieved"), ensure_ascii=False, default=str),
        "prompt_id": values.get("prompt_id"),
        "prompt_version": values.get("prompt_version"),
        "llm_provider": values.get("llm_provider"),
        "llm_model": values.get("llm_model"),
        "attempts": values.get("attempts"),
        "input_tokens": values.get("input_tokens"),
        "output_tokens": values.get("output_tokens"),
        "latency_ms": json.dumps(values.get("latency_ms") or {}),
    })
