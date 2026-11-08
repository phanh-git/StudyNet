"""Schema API nội bộ (plan §13). JSON dùng camelCase để Spring trả nguyên cho frontend."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class CreateSessionIn(CamelModel):
    user_id: int
    scope_type: Literal["GROUP", "ALL"]
    group_id: int | None = None


class SessionOut(CamelModel):
    id: int
    scope_type: str
    group_id: int | None = Field(default=None)
    group_name: str | None = None
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class SessionPage(CamelModel):
    items: list[SessionOut]
    next_cursor: int | None = None


class MessageOut(CamelModel):
    id: int
    role: str
    status: str
    content: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    unverified: bool = False
    suggest_post_question: bool = False
    error_code: str | None = None
    created_at: datetime


class MessagePage(CamelModel):
    items: list[MessageOut]
    next_cursor: int | None = None


class AnswerIn(CamelModel):
    user_id: int
    session_id: int
    content: str = Field(min_length=1, max_length=1000)
    subject_id: int | None = None
    client_message_id: uuid.UUID


class AnswerOut(CamelModel):
    user_message: MessageOut
    assistant_message: MessageOut


def utc(value: datetime) -> datetime:
    """Cột TIMESTAMP của rag.* ghi bằng now() theo giờ UTC của Postgres → gắn tz để FE hiển thị đúng giờ local."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def session_out(row: dict) -> SessionOut:
    return SessionOut(id=row["id"], scope_type=row["scope_type"], group_id=row["scope_group_id"],
                      group_name=row.get("group_name"), title=row.get("title"), created_at=utc(row["created_at"]),
                      updated_at=utc(row["updated_at"]))


def message_out(row: dict, citations: list[dict] | None = None) -> MessageOut:
    return MessageOut(
        id=row["id"], role=row["role"], status=row["status"], content=row["content"],
        citations=citations if citations is not None else (row.get("citations") or []),
        unverified=bool(row.get("unverified")), suggest_post_question=bool(row.get("suggest_post_question")),
        error_code=row.get("error_code"), created_at=utc(row["created_at"]),
    )
