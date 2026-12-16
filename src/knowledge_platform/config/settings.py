"""All environment-driven configuration, in one place (DRY).

Values come from environment variables prefixed `KP_` or from a `.env` file.
See `.env.example` for the full list.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kp:kp@localhost:5432/knowledge_platform"
    domains_dir: Path = Path("domains")
    blob_dir: Path = Path("data/blobs")
    report_dir: Path = Path("data/reports")
    max_source_bytes: int = 100 * 1024 * 1024
    download_timeout_seconds: float = 60.0
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
