"""FastAPI app của rag-service.

    uvicorn app.main:app --host 127.0.0.1 --port 8001

Chỉ bind 127.0.0.1 (plan §12.3): frontend KHÔNG gọi trực tiếp, mọi request đi qua Spring.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import routes_admin, routes_chat, routes_sessions
from app.chat.pipeline import ChatError, ChatPipeline
from app.config import get_settings
from app.db.engine import build_engine
from app.embedding.openai_embedder import OpenAIEmbedder
from app.llm.factory import build_llm
from app.observability.logging import setup_logging
from app.prompts.messages import MessageCatalog
from app.prompts.registry import PromptRegistry

log = logging.getLogger("rag.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings)
    # Fail fast: prompt sai / thiếu key → không khởi động (plan §9.1).
    prompts = PromptRegistry.load(settings.prompts_dir, settings.prompt_versions)
    messages = MessageCatalog.load(settings.prompts_dir / "messages")
    engine = build_engine(settings)
    pipeline = ChatPipeline(settings=settings, engine=engine, llm=build_llm(settings),
                            embedder=OpenAIEmbedder.from_settings(settings), prompts=prompts, messages=messages)
    app.state.settings = settings
    app.state.prompts = prompts
    app.state.engine = engine
    app.state.pipeline = pipeline
    log.info("rag-service sẵn sàng: llm=%s/%s, embedding=%s(%d), prompts=%s", pipeline.llm.provider,
             pipeline.llm.model, pipeline.embedder.model_name, pipeline.embedder.dims, prompts.keys())
    yield
    await engine.dispose()


app = FastAPI(title="StudyNet RAG service", version="0.1.0", lifespan=lifespan,
              docs_url="/internal/docs", openapi_url="/internal/openapi.json")
app.include_router(routes_admin.public_router)
app.include_router(routes_admin.router)
app.include_router(routes_sessions.router)
app.include_router(routes_chat.router)


@app.exception_handler(ChatError)
async def chat_error_handler(_: Request, error: ChatError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": {"code": error.code, "message": error.message}})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, error: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": {"code": "INVALID_INPUT",
                                                             "message": "Dữ liệu gửi lên chưa hợp lệ."}})


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, error: HTTPException) -> JSONResponse:
    detail = error.detail if isinstance(error.detail, dict) else {"code": "ERROR", "message": str(error.detail)}
    return JSONResponse(status_code=error.status_code, content={"detail": detail})
