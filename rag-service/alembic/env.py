"""Alembic chỉ quản lý schema `rag` (Spring quản lý `public` bằng Hibernate ddl-auto)."""

from logging.config import fileConfig

from sqlalchemy import create_engine, text

from alembic import context
from app.config import get_settings
from app.db.models_rag import RAG_SCHEMA, Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    return getattr(obj, "schema", RAG_SCHEMA) in (RAG_SCHEMA, None) if type_ == "table" else True


def run_migrations_online() -> None:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        has_vector = connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
        if not has_vector:
            raise RuntimeError("Chưa có extension pgvector. Chạy `docker compose up -d` (image pgvector) trước.")
        connection.commit()  # kết thúc transaction ngầm của câu kiểm tra, nếu không migration bị rollback
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema=RAG_SCHEMA,
            include_schemas=True,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
