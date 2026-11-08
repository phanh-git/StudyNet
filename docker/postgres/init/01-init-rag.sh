#!/bin/bash
# Chạy MỘT LẦN khi volume Postgres còn trống (docker-entrypoint-initdb.d).
# - Bật extension pgvector.
# - Tạo role rag_service: chỉ SELECT trên public.*, sở hữu schema rag (§7.2).
# - Tạo trước bảng public.rag_outbox (Spring map entity RagOutboxEvent vào đúng bảng này) để cấp được
#   quyền UPDATE trên đúng các cột trạng thái cho worker Python.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v rag_password="$RAG_DB_PASSWORD" <<'EOSQL'
CREATE EXTENSION IF NOT EXISTS vector;

CREATE ROLE rag_service LOGIN PASSWORD :'rag_password';
CREATE SCHEMA IF NOT EXISTS rag AUTHORIZATION rag_service;

GRANT USAGE ON SCHEMA public TO rag_service;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO rag_service;
-- Bảng do Spring (user postgres) tạo sau này cũng tự cấp SELECT cho rag_service.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT SELECT ON TABLES TO rag_service;

CREATE TABLE IF NOT EXISTS public.rag_outbox (
  id              BIGSERIAL PRIMARY KEY,
  event_type      VARCHAR(40)  NOT NULL,
  aggregate_id    BIGINT       NOT NULL,
  payload         JSONB        NOT NULL,
  created_at      TIMESTAMP    NOT NULL DEFAULT now(),
  processed_at    TIMESTAMP,
  attempts        INT          NOT NULL DEFAULT 0,
  next_attempt_at TIMESTAMP,
  last_error      TEXT,
  status          VARCHAR(10)  NOT NULL DEFAULT 'PENDING'
);
CREATE INDEX IF NOT EXISTS rag_outbox_pending_idx ON public.rag_outbox (processed_at, next_attempt_at, id);

GRANT SELECT ON public.rag_outbox TO rag_service;
GRANT UPDATE (processed_at, attempts, next_attempt_at, last_error, status) ON public.rag_outbox TO rag_service;
-- backfill.py của rag-service đẩy event *_UPSERTED vào outbox
GRANT INSERT ON public.rag_outbox TO rag_service;
GRANT USAGE ON SEQUENCE public.rag_outbox_id_seq TO rag_service;
EOSQL
