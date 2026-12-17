"""All environment-driven configuration, in one place (DRY).

Values come from environment variables prefixed `KP_` or from a `.env` file.
See `.env.example` for the full list.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from knowledge_platform.contracts.identity import Role
from knowledge_platform.contracts.retrieval import RetrievalConfig


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KP_", env_file=".env", extra="ignore", env_nested_delimiter="__"
    )

    database_url: str = "postgresql+psycopg://kp:kp@localhost:5432/knowledge_platform"
    domains_dir: Path = Path("domains")
    blob_dir: Path = Path("data/blobs")
    report_dir: Path = Path("data/reports")
    eval_dir: Path = Path("data/evals")
    max_source_bytes: int = 100 * 1024 * 1024
    download_timeout_seconds: float = 60.0

    # Embeddings (ADR-012). The prefixes are what E5-family models expect.
    embedder: str = "sentence_transformers"
    embedding_model: str = "intfloat/multilingual-e5-base"
    embedding_query_prefix: str = "query: "
    embedding_passage_prefix: str = "passage: "
    embedding_batch_size: int = 32

    # Answer generation (ADR-012): a local open-weight model behind llama.cpp by default.
    # If the LLM is unreachable the chat answers with a clear error.
    llm: str = "openai_compatible"
    llm_model: str = "gemma-4-12b-it-qat-q4_0"  # name the llm service serves the weights under
    # Weights for the local llm service: `kp download-llm` puts this file in llm_models_dir,
    # which docker-compose.yml mounts read-only into the llama.cpp container.
    llm_gguf_repo: str = "google/gemma-4-12B-it-qat-q4_0-gguf"
    llm_gguf_file: str = "gemma-4-12b-it-qat-q4_0.gguf"
    llm_models_dir: Path = Path("data/models/llm")
    # 127.0.0.1, not localhost: on Windows, Python tries IPv6 ::1 first and loses ~2 s per
    # connection before falling back (the llm port is bound to IPv4 127.0.0.1 only).
    llm_base_url: str = "http://127.0.0.1:8080/v1"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 4096
    llm_thinking: bool = False  # reasoning before answering: better on hard cases, ~10x slower
    llm_timeout_seconds: float = 300.0
    # Only for KP_LLM=anthropic (then also set KP_LLM_MODEL, e.g. claude-opus-5-5)
    llm_effort: str = "medium"
    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"

    # Retrieval defaults (a domain pack may override them), e.g. KP_RETRIEVAL__MODE=vector
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    reranker_model: str = "BAAI/bge-reranker-v2-m3"  # for retrieval.reranker=cross_encoder
    # Evidence package sent to the LLM
    max_context_tokens: int = 6000
    chat_engine: Literal["agent", "chain"] = "agent"  # chain: the fixed Phase 2-4 pipeline
    agent_deadline_seconds: float = 120.0

    # Chat UI -> API
    api_url: str = "http://localhost:8000"
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "text"  # json in Docker: one object per line
    otel_endpoint: str | None = None  # OTLP/HTTP collector, e.g. http://jaeger:4318 (ADR-018)

    # Sign-in (ADR-016). dev trusts X-User-Id/X-User-Role headers: local development only.
    auth_mode: Literal["dev", "oidc"] = "dev"
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_role_claim: str = "roles"
    oidc_role_map: dict[str, Role] = Field(
        default_factory=lambda: {"curator": Role.CURATOR, "admin": Role.ADMIN},
        description='Identity-provider role name -> our role, e.g. {"hr": "curator"}.',
    )

    # Abuse and overload protection (one API process; ADR-016)
    rate_limit_per_minute: int = 20  # chat requests per user
    max_concurrent_chats: int = 4  # more wait, then get 503
    chat_queue_seconds: float = 30.0
    max_request_bytes: int = 64 * 1024

    # Retention: `kp purge` deletes conversations and review requests older than this
    retention_days: int = 90


@lru_cache
def get_settings() -> Settings:
    return Settings()
