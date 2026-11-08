from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import bind_request_id, verify_internal_token
from app.schemas.chat import AnswerIn, AnswerOut

router = APIRouter(prefix="/internal/chat", dependencies=[Depends(verify_internal_token)])


@router.post("/answer", response_model=AnswerOut)
async def answer(body: AnswerIn, request: Request, request_id: str = Depends(bind_request_id)) -> AnswerOut:
    return await request.app.state.pipeline.answer(body, request_id)
