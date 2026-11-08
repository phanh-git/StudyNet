"""Quản lý phiên chat (plan §13.2, UC-C). Chỉ chủ phiên thao tác được; sai chủ → 404 (không lộ phiên tồn tại)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import bind_request_id, verify_internal_token
from app.chat.citations import hide_citations_outside
from app.chat.permissions import approved_group_ids
from app.chat.pipeline import ChatError
from app.db.repositories import chat_repo
from app.schemas.chat import CreateSessionIn, MessagePage, SessionOut, SessionPage, message_out, session_out

router = APIRouter(prefix="/internal/sessions", dependencies=[Depends(verify_internal_token), Depends(bind_request_id)])

SESSION_PAGE = 20
MESSAGE_PAGE = 50


@router.post("", response_model=SessionOut, status_code=201)
async def create_session(body: CreateSessionIn, request: Request) -> SessionOut:
    engine = request.app.state.engine
    async with engine.begin() as conn:
        if body.scope_type == "GROUP":
            if body.group_id is None:
                raise ChatError(400, "INVALID_INPUT", "Thiếu groupId cho phiên chat của nhóm.")
            if body.group_id not in await approved_group_ids(conn, body.user_id):
                raise ChatError(403, "NOT_GROUP_MEMBER", "Bạn cần là thành viên đã được duyệt của nhóm để dùng trợ lý.")
        row = await chat_repo.create_session(conn, user_id=body.user_id, scope_type=body.scope_type,
                                             scope_group_id=body.group_id if body.scope_type == "GROUP" else None)
    return session_out(row)


@router.get("", response_model=SessionPage)
async def list_sessions(request: Request, user_id: int = Query(alias="userId"),
                        scope_type: str | None = Query(default=None, alias="scopeType"),
                        group_id: int | None = Query(default=None, alias="groupId"),
                        cursor: int | None = None) -> SessionPage:
    async with request.app.state.engine.begin() as conn:
        rows = await chat_repo.list_sessions(conn, user_id=user_id, scope_type=scope_type, group_id=group_id,
                                             before_id=cursor, limit=SESSION_PAGE + 1)
    has_more = len(rows) > SESSION_PAGE
    rows = rows[:SESSION_PAGE]
    return SessionPage(items=[session_out(r) for r in rows], next_cursor=rows[-1]["id"] if has_more else None)


@router.get("/{session_id}/messages", response_model=MessagePage)
async def list_messages(session_id: int, request: Request, user_id: int = Query(alias="userId"),
                        cursor: int | None = None) -> MessagePage:
    async with request.app.state.engine.begin() as conn:
        if await chat_repo.get_session(conn, session_id, user_id) is None:
            raise ChatError(404, "SESSION_NOT_FOUND", "Không tìm thấy phiên chat.")
        allowed = set(await approved_group_ids(conn, user_id))
        rows = await chat_repo.list_messages(conn, session_id, before_id=cursor, limit=MESSAGE_PAGE + 1)
    has_more = len(rows) > MESSAGE_PAGE
    rows = rows[-MESSAGE_PAGE:]
    items = [message_out(r, hide_citations_outside(r.get("citations"), allowed)) for r in rows]
    return MessagePage(items=items, next_cursor=rows[0]["id"] if has_more and rows else None)


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: int, request: Request, user_id: int = Query(alias="userId")) -> Response:
    async with request.app.state.engine.begin() as conn:
        if not await chat_repo.soft_delete_session(conn, session_id, user_id):
            raise ChatError(404, "SESSION_NOT_FOUND", "Không tìm thấy phiên chat.")
    return Response(status_code=204)
