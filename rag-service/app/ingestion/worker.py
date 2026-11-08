"""Worker đồng bộ chỉ mục từ public.rag_outbox (plan §6.2).

    python -m app.ingestion.worker            # chạy liên tục, poll mỗi 2s
    python -m app.ingestion.worker --once     # xử lý hết event đang chờ rồi thoát (dùng cho test/backfill)

Mỗi event được claim bằng `FOR UPDATE SKIP LOCKED` và xử lý trong CÙNG transaction với việc đánh dấu
outbox → chạy nhiều worker song song an toàn, event không bị xử lý trùng hay mất.
Lỗi → attempts += 1, next_attempt_at = now() + min(2^attempts * 30s, 1h); attempts ≥ 8 → DEAD.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import signal
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings, get_settings
from app.db.engine import build_engine
from app.embedding.openai_embedder import OpenAIEmbedder
from app.ingestion.handlers import handle_event
from app.ingestion.indexer import Indexer
from app.observability.logging import setup_logging

log = logging.getLogger("rag.worker")

MAX_ATTEMPTS = 8

_CLAIM_SQL = text("""
    SELECT id, event_type, aggregate_id, payload, attempts
    FROM public.rag_outbox
    WHERE processed_at IS NULL AND (next_attempt_at IS NULL OR next_attempt_at <= now())
    ORDER BY id
    LIMIT 1
    FOR UPDATE SKIP LOCKED
""")


def backoff_seconds(attempts: int) -> int:
    return min(2 ** attempts * 30, 3600)


@dataclass
class ProcessOutcome:
    event_id: int
    event_type: str
    ok: bool
    summary: str


async def process_one(engine: AsyncEngine, indexer: Indexer) -> ProcessOutcome | None:
    async with engine.begin() as conn:
        row = (await conn.execute(_CLAIM_SQL)).mappings().first()
        if row is None:
            return None
        payload = row["payload"] if isinstance(row["payload"], dict) else json.loads(row["payload"] or "{}")
        try:
            async with conn.begin_nested():  # savepoint: handler lỗi không làm hỏng việc ghi trạng thái outbox
                result = await handle_event(conn, indexer, row["event_type"], row["aggregate_id"], payload)
            await conn.execute(text("""
                UPDATE public.rag_outbox
                SET processed_at = now(), status = 'DONE', attempts = attempts + 1, last_error = NULL
                WHERE id = :id
            """), {"id": row["id"]})
            summary = ", ".join(filter(None, [
                f"indexed={result.indexed}" if result.indexed else "",
                f"unchanged={len(result.unchanged)}" if result.unchanged else "",
                f"skipped={result.skipped}" if result.skipped else "",
                f"failed={result.failed}" if result.failed else "",
                f"deleted={result.deleted}" if result.deleted else "",
            ])) or "no-op"
            return ProcessOutcome(row["id"], row["event_type"], True, summary)
        except Exception as error:  # noqa: BLE001 – mọi lỗi đều phải được ghi lại vào outbox
            attempts = row["attempts"] + 1
            dead = attempts >= MAX_ATTEMPTS
            log.warning("event #%s %s lỗi (lần %d): %s", row["id"], row["event_type"], attempts, error)
            await conn.execute(text("""
                UPDATE public.rag_outbox
                SET attempts = :attempts, last_error = :error,
                    next_attempt_at = now() + make_interval(secs => :delay),
                    status = CASE WHEN :dead THEN 'DEAD' ELSE 'PENDING' END,
                    processed_at = CASE WHEN :dead THEN now() ELSE NULL END
                WHERE id = :id
            """), {"attempts": attempts, "error": str(error)[:2000], "delay": backoff_seconds(attempts),
                   "dead": dead, "id": row["id"]})
            return ProcessOutcome(row["id"], row["event_type"], False, str(error))


async def drain(engine: AsyncEngine, indexer: Indexer, *, max_events: int | None = None) -> list[ProcessOutcome]:
    outcomes: list[ProcessOutcome] = []
    while max_events is None or len(outcomes) < max_events:
        outcome = await process_one(engine, indexer)
        if outcome is None:
            break
        outcomes.append(outcome)
        log.info("event #%s %s → %s%s", outcome.event_id, outcome.event_type,
                 "OK " if outcome.ok else "LỖI ", outcome.summary)
    return outcomes


def build_indexer(settings: Settings) -> Indexer:
    return Indexer(OpenAIEmbedder.from_settings(settings), settings.uploads_dir)


async def run(settings: Settings, *, once: bool, poll_s: float) -> None:
    engine = build_engine(settings)
    indexer = build_indexer(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    log.info("rag-worker bắt đầu (uploads_dir=%s, once=%s)", settings.uploads_dir, once)
    try:
        while not stop.is_set():
            processed = await drain(engine, indexer)
            if once:
                break
            if not processed:
                try:
                    await asyncio.wait_for(stop.wait(), timeout=poll_s)
                except TimeoutError:
                    pass
    finally:
        await engine.dispose()
        log.info("rag-worker dừng")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="xử lý hết event đang chờ rồi thoát")
    parser.add_argument("--poll", type=float, default=2.0, help="chu kỳ poll (giây)")
    args = parser.parse_args()
    settings = get_settings()
    setup_logging(settings)
    asyncio.run(run(settings, once=args.once, poll_s=args.poll))


if __name__ == "__main__":
    main()
