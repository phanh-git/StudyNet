"""Cấu hình tập trung. Mọi ngưỡng/tham số đều đọc từ env để chạy ablation mà không sửa code."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_ROOT = Path(__file__).resolve().parent.parent

LLMProviderName = Literal["gemini", "deepseek"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=SERVICE_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- App ----
    app_env: Literal["dev", "prod", "test"] = "dev"
    log_level: str = "INFO"
    log_prompts: bool = False
    internal_token: SecretStr = SecretStr("")

    # ---- Paths ----
    database_url: str = "postgresql+psycopg://rag_service:rag_service_dev@localhost:5432/studynet_db"
    uploads_dir: Path = Path("../backend/uploads")
    prompts_dir: Path = SERVICE_ROOT / "prompts"

    # ---- Embedding ----
    openai_api_key: SecretStr = SecretStr("")
    embedding_model: str = "text-embedding-3-large"
    embedding_dims: int = 1536
    embedding_batch_size: int = Field(default=64, ge=1, le=2048)
    embedding_timeout_s: float = 30.0

    # ---- LLM ----
    llm_provider: LLMProviderName = "gemini"
    llm_fallback_provider: LLMProviderName | None = None

    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    gemini_thinking_budget: int | None = None

    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"

    # ---- Retry / timeout (§11) ----
    retry_max_attempts: int = Field(default=3, ge=1, le=6)
    retry_base_delay_s: float = 0.5
    retry_max_delay_s: float = 8.0
    llm_deadline_s: float = 30.0          # tổng thời gian dành cho LLM trong 1 request chat
    answer_timeout_s: float = 20.0        # timeout cho mỗi lần gọi prompt answer
    condense_timeout_s: float = 8.0

    # ---- Chat ----
    history_turns: int = 6
    max_question_chars: int = 1000

    # ---- Retrieval (§8) ----
    k_vec: int = 30
    k_kw: int = 30
    rrf_k: int = 60
    min_sim: float = 0.30
    max_sources: int = 8
    max_chunks_per_doc: int = 3
    context_token_budget: int = 6000
    w_engagement: float = 0.1
    w_material_attachment: float = 0.05

    # ---- Prompt versions (§9.1) ----
    prompt_version_condense_question: str = "v1"
    prompt_version_answer: str = "v1"
    prompt_version_repair_answer: str = "v1"

    @field_validator("llm_fallback_provider", "gemini_thinking_budget", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("uploads_dir", "prompts_dir", mode="after")
    @classmethod
    def _resolve_relative(cls, value: Path) -> Path:
        return value if value.is_absolute() else (SERVICE_ROOT / value).resolve()

    @property
    def prompt_versions(self) -> dict[str, str]:
        return {
            "condense_question": self.prompt_version_condense_question,
            "answer": self.prompt_version_answer,
            "repair_answer": self.prompt_version_repair_answer,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
