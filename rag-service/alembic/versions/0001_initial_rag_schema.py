"""Schema rag ban đầu (plan §7.2).

Revision ID: 0001
Revises:
Create Date: 2026-11-08
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE rag.documents (
      id                BIGSERIAL PRIMARY KEY,
      source_type       VARCHAR(12) NOT NULL CHECK (source_type IN ('POST','COMMENT','ATTACHMENT')),
      post_id           BIGINT NOT NULL,
      comment_id        BIGINT,
      group_id          BIGINT NOT NULL,
      subject_id        BIGINT,
      author_id         BIGINT NOT NULL,
      post_type         VARCHAR(20),
      file_name         TEXT,
      source_created_at TIMESTAMP,
      content_hash      CHAR(64) NOT NULL,
      status            VARCHAR(10) NOT NULL DEFAULT 'PENDING'
                        CHECK (status IN ('PENDING','INDEXED','SKIPPED','FAILED')),
      skip_reason       TEXT,
      error             TEXT,
      chunk_count       INT NOT NULL DEFAULT 0,
      embedding_model   VARCHAR(60),
      indexed_at        TIMESTAMP,
      CONSTRAINT documents_source_uq UNIQUE NULLS NOT DISTINCT (source_type, post_id, comment_id)
    );
    CREATE INDEX documents_post_idx ON rag.documents (post_id);
    CREATE INDEX documents_group_idx ON rag.documents (group_id);

    CREATE TABLE rag.chunks (
      id              BIGSERIAL PRIMARY KEY,
      document_id     BIGINT NOT NULL REFERENCES rag.documents(id) ON DELETE CASCADE,
      source_type     VARCHAR(12) NOT NULL,
      post_id         BIGINT NOT NULL,
      comment_id      BIGINT,
      group_id        BIGINT NOT NULL,
      subject_id      BIGINT,
      post_type       VARCHAR(20),
      chunk_index     INT NOT NULL,
      page_from       INT,
      page_to         INT,
      content         TEXT NOT NULL,
      embed_text      TEXT NOT NULL,
      content_norm    TEXT NOT NULL,
      tsv             TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content_norm)) STORED,
      token_count     INT NOT NULL,
      embedding       VECTOR(1536) NOT NULL,
      embedding_model VARCHAR(60) NOT NULL,
      created_at      TIMESTAMP NOT NULL DEFAULT now()
    );
    CREATE INDEX chunks_embedding_hnsw ON rag.chunks USING hnsw (embedding vector_cosine_ops);
    CREATE INDEX chunks_tsv_gin ON rag.chunks USING gin (tsv);
    CREATE INDEX chunks_group_idx ON rag.chunks (group_id, subject_id);
    CREATE INDEX chunks_post_idx ON rag.chunks (post_id);
    CREATE INDEX chunks_document_idx ON rag.chunks (document_id);

    CREATE TABLE rag.chat_sessions (
      id             BIGSERIAL PRIMARY KEY,
      user_id        BIGINT NOT NULL,
      scope_type     VARCHAR(6) NOT NULL CHECK (scope_type IN ('GROUP','ALL')),
      scope_group_id BIGINT,
      title          VARCHAR(120),
      created_at     TIMESTAMP NOT NULL DEFAULT now(),
      updated_at     TIMESTAMP NOT NULL DEFAULT now(),
      deleted_at     TIMESTAMP,
      CHECK ((scope_type = 'GROUP') = (scope_group_id IS NOT NULL))
    );
    CREATE INDEX chat_sessions_user_idx ON rag.chat_sessions (user_id, updated_at DESC);

    CREATE TABLE rag.chat_messages (
      id                  BIGSERIAL PRIMARY KEY,
      session_id          BIGINT NOT NULL REFERENCES rag.chat_sessions(id) ON DELETE CASCADE,
      role                VARCHAR(10) NOT NULL CHECK (role IN ('user','assistant')),
      client_message_id   UUID,
      reply_to_id         BIGINT REFERENCES rag.chat_messages(id) ON DELETE CASCADE,
      content             TEXT NOT NULL,
      standalone_question TEXT,
      subject_filter_id   BIGINT,
      status              VARCHAR(16) NOT NULL,
      citations           JSONB,
      unverified          BOOLEAN NOT NULL DEFAULT false,
      suggest_post_question BOOLEAN NOT NULL DEFAULT false,
      error_code          VARCHAR(40),
      created_at          TIMESTAMP NOT NULL DEFAULT now(),
      CONSTRAINT chat_messages_client_uq UNIQUE (session_id, client_message_id)
    );
    CREATE INDEX chat_messages_session_idx ON rag.chat_messages (session_id, id);

    CREATE TABLE rag.answer_traces (
      message_id     BIGINT PRIMARY KEY REFERENCES rag.chat_messages(id) ON DELETE CASCADE,
      request_id     VARCHAR(64),
      retrieved      JSONB,
      prompt_id      VARCHAR(60),
      prompt_version VARCHAR(20),
      llm_provider   VARCHAR(20),
      llm_model      VARCHAR(60),
      attempts       INT,
      input_tokens   INT,
      output_tokens  INT,
      latency_ms     JSONB,
      created_at     TIMESTAMP NOT NULL DEFAULT now()
    );

    CREATE TABLE rag.chat_feedback (
      message_id BIGINT PRIMARY KEY REFERENCES rag.chat_messages(id) ON DELETE CASCADE,
      user_id    BIGINT NOT NULL,
      rating     SMALLINT NOT NULL CHECK (rating IN (-1, 1)),
      reason     VARCHAR(40),
      comment    TEXT,
      created_at TIMESTAMP NOT NULL DEFAULT now()
    );
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS rag.chat_feedback, rag.answer_traces, rag.chat_messages, rag.chat_sessions,
                         rag.chunks, rag.documents CASCADE;
    """)
