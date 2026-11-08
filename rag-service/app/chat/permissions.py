"""Phân quyền dữ liệu của chatbot (plan §12.1).

Danh sách nhóm được phép tính ở MỖI request từ public.group_members (không cache, không tin dữ liệu
do Spring/FE truyền vào). Rời nhóm → mất quyền ngay ở câu hỏi kế tiếp.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def approved_group_ids(conn: AsyncConnection, user_id: int) -> list[int]:
    rows = await conn.execute(text("""
        SELECT group_id FROM public.group_members
        WHERE user_id = :uid AND membership_status = 'APPROVED'
        ORDER BY group_id
    """), {"uid": user_id})
    return [r[0] for r in rows]


async def group_name(conn: AsyncConnection, group_id: int) -> str | None:
    return (await conn.execute(text("SELECT name FROM public.groups WHERE id = :gid"), {"gid": group_id})).scalar()


def scoped_groups(approved: list[int], scope_type: str, scope_group_id: int | None) -> list[int]:
    """Giao giữa nhóm user được duyệt và phạm vi của phiên."""
    if scope_type == "GROUP":
        return [scope_group_id] if scope_group_id in approved else []
    return list(approved)
