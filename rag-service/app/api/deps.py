from __future__ import annotations

import hmac
import uuid

from fastapi import Header, HTTPException, Request

from app.observability.logging import request_id_var


async def verify_internal_token(request: Request, x_internal_token: str | None = Header(default=None)) -> None:
    """Plan §12.3: /internal/* chỉ dành cho Spring – so sánh hằng thời gian."""
    expected = request.app.state.settings.internal_token.get_secret_value()
    if not expected or not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail={"code": "UNAUTHORIZED", "message": "Sai internal token."})


async def bind_request_id(x_request_id: str | None = Header(default=None)) -> str:
    value = (x_request_id or uuid.uuid4().hex)[:64]
    request_id_var.set(value)
    return value
