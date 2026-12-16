"""End to end: `_fixture` pack -> database, idempotent, failures visible and recoverable."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.config import Settings
from knowledge_platform.contracts import InvalidSourceError
from knowledge_platform.db import models
from knowledge_platform.domains import load_domain
from knowledge_platform.ingestion.acquisition import SourceError
from knowledge_platform.ingestion.pipeline import IngestContext, ingest_domain
from knowledge_platform.storage import LocalBlobStore


@pytest.fixture
def ctx(engine: Engine, tmp_path: Path) -> Iterator[IngestContext]:
    settings = Settings(blob_dir=tmp_path / "blobs", report_dir=tmp_path / "reports")
    yield IngestContext(
        sessions=sessionmaker(bind=engine, expire_on_commit=False),
        blobs=LocalBlobStore(settings.blob_dir),
        settings=settings,
    )
    with engine.begin() as conn:  # ingestion commits: leave an empty database behind
        conn.execute(text("TRUNCATE domains, ingestion_runs CASCADE"))


@pytest.fixture
def pack(domains_dir: Path, tmp_path: Path) -> Path:
    """A private copy of the fixture pack that tests may change."""
    return Path(shutil.copytree(domains_dir / "_fixture", tmp_path / "_fixture"))


def counts(session: Session) -> dict[str, int]:
    return {
        model.__tablename__: session.scalar(select(func.count()).select_from(model)) or 0
        for model in (models.DocumentVersion, models.Section, models.Chunk)
    }


def test_ingest_twice_creates_no_duplicates(ctx: IngestContext, pack: Path) -> None:
    config = load_domain(pack)
    first = ingest_domain(config, pack, ctx)
    with ctx.sessions() as session:
        after_first = counts(session)
        section_ids = set(session.scalars(select(models.Section.id)))

    second = ingest_domain(config, pack, ctx)
    forced = ingest_domain(config, pack, ctx, force=True)

    assert [r.status for r in first] == ["ingested", "ingested"]
    assert [r.status for r in second] == ["unchanged", "unchanged"]
    assert [r.status for r in forced] == ["ingested", "ingested"]
    with ctx.sessions() as session:
        assert counts(session) == after_first
        assert set(session.scalars(select(models.Section.id))) == section_ids  # stable IDs
        runs = session.scalars(select(models.IngestionRun.status)).all()
    assert after_first == {"document_versions": 2, "sections": 20, "chunks": 20}
    assert runs == ["succeeded"] * 6
    assert (ctx.settings.report_dir / "_fixture" / "handbook_2025.md").is_file()


def test_sections_are_queryable_by_level_and_label(ctx: IngestContext, pack: Path) -> None:
    ingest_domain(load_domain(pack), pack, ctx)
    with ctx.sessions() as session:
        rule = session.scalars(
            select(models.Section)
            .join(models.DocumentVersion)
            .where(
                models.DocumentVersion.source_id == "handbook_2025",
                models.Section.level == "rule",
                models.Section.label == "B2",
            )
        ).one()
        chunk = session.scalars(
            select(models.Chunk).where(models.Chunk.section_id == rule.id)
        ).one()
    assert rule.title == "Watering"
    assert (rule.page_start, rule.page_end) == (1, 1)
    assert chunk.role == "child"
    assert chunk.text.startswith("Part II Using the garden \u203a Rule B2 Watering\n")
    assert chunk.parent_chunk_id is not None


def test_failure_is_recorded_quarantined_and_recoverable(ctx: IngestContext, pack: Path) -> None:
    source_file = pack / "documents" / "handbook_2025.txt"
    good = source_file.read_bytes()
    source_file.write_bytes(b"\xff\xfe not utf-8")
    config = load_domain(pack)

    with pytest.raises(InvalidSourceError):
        ingest_domain(config, pack, ctx)
    with ctx.sessions() as session:
        failed = session.scalars(
            select(models.IngestionRun).where(models.IngestionRun.status == "failed")
        ).one()
    assert failed.error is not None and "InvalidSourceError" in failed.error
    assert any((ctx.settings.blob_dir / "quarantine").iterdir())

    source_file.write_bytes(good)  # fix the source and simply re-run
    assert [r.status for r in ingest_domain(config, pack, ctx)] == ["unchanged", "ingested"]


def test_changed_source_is_refused_not_overwritten(ctx: IngestContext, pack: Path) -> None:
    config = load_domain(pack)
    ingest_domain(config, pack, ctx)
    source_file = pack / "documents" / "handbook_2025.txt"
    source_file.write_text(source_file.read_text() + "\nRule C2. New rule\n")

    with pytest.raises(SourceError, match="changed since it was ingested"):
        ingest_domain(config, pack, ctx)
    with ctx.sessions() as session:
        assert counts(session)["document_versions"] == 2
