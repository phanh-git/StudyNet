"""Health check (plan §13.2). /healthz công khai (liveness, không lộ thông tin); /internal/health cần token."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text

from app.api.deps import verify_internal_token
from app.llm.base import ChatMessage, GenerationParams
from app.llm.errors import ProviderError

public_router = APIRouter()
router = APIRouter(prefix="/internal", dependencies=[Depends(verify_internal_token)])


@public_router.get("/healthz")
async def liveness() -> dict:
    return {"status": "ok"}


@router.get("/health")
async def health(request: Request, deep: bool = False) -> dict:
    state = request.app.state
    result: dict = {
        "status": "ok",
        "llm": {"provider": state.pipeline.llm.provider, "model": state.pipeline.llm.model},
        "embedding": {"model": state.pipeline.embedder.model_name, "dims": state.pipeline.embedder.dims},
        "prompts": state.prompts.keys(),
    }
    try:
        async with state.engine.connect() as conn:
            result["db"] = {
                "pgvector": await conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")),
                "chunks": await conn.scalar(text("SELECT count(*) FROM rag.chunks")),
                "pendingOutbox": await conn.scalar(
                    text("SELECT count(*) FROM public.rag_outbox WHERE processed_at IS NULL")),
            }
    except Exception as error:  # noqa: BLE001
        result["status"] = "degraded"
        result["db"] = {"error": str(error)[:200]}

    if deep:  # gọi thử provider (tốn vài token) – chỉ dùng khi debug
        try:
            await state.pipeline.embedder.embed(["ping"])
            result["embedding"]["ok"] = True
        except ProviderError as error:
            result["status"], result["embedding"]["error"] = "degraded", str(error)
        try:
            await state.pipeline.llm.generate([ChatMessage(role="user", content="Trả lời đúng một từ: OK")],
                                              GenerationParams(max_output_tokens=16, timeout_s=10))
            result["llm"]["ok"] = True
        except ProviderError as error:
            result["status"], result["llm"]["error"] = "degraded", str(error)
    return result
