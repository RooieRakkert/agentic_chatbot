"""All environment-driven configuration, in one place (DRY).

Values come from environment variables prefixed `KP_` or from a `.env` file.
See `.env.example` for the full list.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kp:kp@localhost:5432/knowledge_platform"
    domains_dir: Path = Path("domains")
    blob_dir: Path = Path("data/blobs")
    report_dir: Path = Path("data/reports")
    max_source_bytes: int = 100 * 1024 * 1024
    download_timeout_seconds: float = 60.0

    # Embeddings (ADR-012). The prefixes are what E5-family models expect.
    embedder: str = "sentence_transformers"
    embedding_model: str = "intfloat/multilingual-e5-base"
    embedding_query_prefix: str = "query: "
    embedding_passage_prefix: str = "passage: "
    embedding_batch_size: int = 32

    # Answer generation (ADR-012). Without an API key the chat answers with a clear error.
    llm: str = "anthropic"
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"
    llm_timeout_seconds: float = 120.0
    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"

    # Retrieval and the evidence package
    retrieval_k: int = 8
    min_evidence_score: float = 0.80
    max_context_tokens: int = 6000

    # Chat UI -> API
    api_url: str = "http://localhost:8000"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
