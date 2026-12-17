"""Disposable test database: a fresh Postgres database per test session, migrated to head.

Needs Postgres from `make up`. Locally the tests are skipped when it is not running;
in CI (KP_REQUIRE_DB=1) they fail instead, so a broken database is never hidden.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from knowledge_platform.chat import ChatService
from knowledge_platform.config import Settings, get_settings
from knowledge_platform.contracts import RetrievalConfig
from knowledge_platform.domains import load_domain
from knowledge_platform.embedding.hashing import HashingEmbedder
from knowledge_platform.ingestion.embeddings import embed_domain
from knowledge_platform.ingestion.pipeline import IngestContext, ingest_domain
from knowledge_platform.retrieval import HybridRetriever
from knowledge_platform.storage import LocalBlobStore
from tests.conftest import REPO_ROOT
from tests.fakes import ScriptedLLM


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.nodeid:
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    base_url = make_url(get_settings().database_url)
    admin = create_engine(base_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        admin.connect().close()
    except OperationalError as exc:
        admin.dispose()
        message = f"Postgres not reachable at {base_url.host}:{base_url.port} (run `make up`)"
        if os.environ.get("KP_REQUIRE_DB") == "1":
            pytest.fail(f"{message}\n{exc}")
        pytest.skip(message)

    name = f"kp_test_{uuid.uuid4().hex[:8]}"
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = base_url.set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def alembic_config(database_url: str) -> Config:
    config = Config(REPO_ROOT / "alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture(scope="session")
def engine(alembic_config: Config, database_url: str) -> Iterator[Engine]:
    command.upgrade(alembic_config, "head")
    engine = create_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def service(
    engine: Engine, domains_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[ChatService]:
    """`_fixture` ingested and embedded (hashing embedder); the LLM is scripted."""
    tmp = tmp_path_factory.mktemp("chat")
    settings = Settings(
        domains_dir=domains_dir,
        blob_dir=tmp / "blobs",
        report_dir=tmp / "reports",
        # hashing-embedder scores are lower than real ones
        retrieval=RetrievalConfig(k=3, min_evidence_score=0.2),
    )
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    pack = domains_dir / "_fixture"
    domain = load_domain(pack)
    ingest_domain(
        domain, pack, IngestContext(sessions, LocalBlobStore(settings.blob_dir), settings)
    )
    embedder = HashingEmbedder()
    embed_domain(domain.id, sessions, embedder)
    yield ChatService(
        sessions=sessions,
        retriever=HybridRetriever(sessions, embedder),
        llm=ScriptedLLM(),
        domains={domain.id: domain},
        settings=settings,
    )
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE domains, ingestion_runs CASCADE"))
