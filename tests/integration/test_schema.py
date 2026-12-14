"""Schema v1 behaves as designed: generic, domain-keyed, versions immutable-friendly."""

from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from knowledge_platform.db.models import Chunk, Document, DocumentVersion, Domain, Section


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session whose changes are rolled back after each test."""
    with engine.connect() as conn, conn.begin() as transaction:
        with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


def make_version(session: Session, sha: str = "a" * 64, **overrides: object) -> DocumentVersion:
    # No ORM relationships (KISS), so flush parents before children.
    session.add(Domain(id="_fixture", name="Fixture"))
    session.flush()
    document = Document(domain_id="_fixture", key="handbook", title="Handbook")
    session.add(document)
    session.flush()
    values: dict[str, object] = {
        "document_id": document.id,
        "source_id": "handbook_2024",
        "version_label": "2024",
        "valid_from": date(2024, 1, 1),
        "valid_until": date(2024, 12, 31),
        "source_url": "https://example.org/handbook",
        "sha256": sha,
        "blob_key": f"sources/{sha}",
        "retrieved_at": datetime.now(UTC),
    } | overrides
    version = DocumentVersion(**values)
    session.add(version)
    session.flush()
    return version


def test_document_tree_round_trip(session: Session) -> None:
    version = make_version(session)
    part = Section(document_version_id=version.id, level="part", label="I", position=0)
    session.add(part)
    session.flush()
    rule = Section(
        document_version_id=version.id, parent_id=part.id, level="rule", label="A1", position=1
    )
    session.add(rule)
    session.flush()
    session.add(
        Chunk(
            section_id=rule.id,
            domain_id="_fixture",
            document_version_id=version.id,
            text="Anyone may join.",
            content_hash="h",
        )
    )
    session.flush()

    chunk = session.scalars(select(Chunk).where(Chunk.domain_id == "_fixture")).one()
    assert session.get(Section, chunk.section_id) == rule
    session.refresh(version)
    assert version.review_status == "pending"


def test_validity_period_must_be_ordered(session: Session) -> None:
    with pytest.raises(IntegrityError, match="valid_period"):
        make_version(session, valid_until=date(2023, 12, 31))


def test_same_file_cannot_be_ingested_twice(session: Session) -> None:
    version = make_version(session)
    session.add(
        DocumentVersion(
            document_id=version.document_id,
            source_id="other",
            version_label="x",
            valid_from=date(2024, 1, 1),
            source_url="https://example.org",
            sha256=version.sha256,
            blob_key="k",
            retrieved_at=datetime.now(UTC),
        )
    )
    with pytest.raises(IntegrityError, match="sha256"):
        session.flush()


def test_pgvector_extension_is_enabled(session: Session) -> None:
    assert session.scalar(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")) == 1


def test_downgrade_and_upgrade_again(alembic_config: Config, engine: Engine) -> None:
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(alembic_config, "head")
    assert "chunks" in inspect(engine).get_table_names()
