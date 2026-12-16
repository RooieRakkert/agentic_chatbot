"""Database reads and writes, as plain functions taking a Session (KISS: no repository classes).

Writes are idempotent: IDs are deterministic (see `document_id` / `version_id` and the
ingestion stages), and a version's sections and chunks are replaced as a whole.
"""

import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from knowledge_platform.contracts import Chunk, DocumentVersion, DomainConfig, Section
from knowledge_platform.db import models

ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "knowledge-platform")


def document_id(domain_id: str, key: str) -> UUID:
    return uuid.uuid5(ID_NAMESPACE, f"{domain_id}/{key}")


def version_id(document: UUID, source_id: str) -> UUID:
    return uuid.uuid5(document, source_id)


def ensure_domain(session: Session, config: DomainConfig) -> None:
    statement = pg_insert(models.Domain).values(id=config.id, name=config.name)
    session.execute(
        statement.on_conflict_do_update(index_elements=["id"], set_={"name": config.name})
    )


def ensure_document(session: Session, domain_id: str, key: str, title: str) -> UUID:
    doc_id = document_id(domain_id, key)
    statement = pg_insert(models.Document).values(
        id=doc_id, domain_id=domain_id, key=key, title=title
    )
    session.execute(statement.on_conflict_do_update(index_elements=["id"], set_={"title": title}))
    return doc_id


def get_version(session: Session, version: UUID) -> models.DocumentVersion | None:
    return session.get(models.DocumentVersion, version)


def save_version(
    session: Session,
    version: DocumentVersion,
    parser_version: str,
    sections: list[Section],
    chunks: list[Chunk],
) -> None:
    """Insert or update the version row and replace all its sections and chunks."""
    values = version.model_dump() | {
        "source_url": str(version.source_url),
        "parser_version": parser_version,
    }
    statement = pg_insert(models.DocumentVersion).values(values)
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["id"],
            set_={"parser_version": parser_version, "retrieved_at": version.retrieved_at},
        )
    )
    # Sections cascade to their chunks. Parents come before children in both lists.
    session.execute(delete(models.Section).where(models.Section.document_version_id == version.id))
    if sections:
        session.execute(insert(models.Section), [s.model_dump() for s in sections])
    if chunks:
        session.execute(insert(models.Chunk), [c.model_dump() for c in chunks])


def start_run(session: Session, domain_id: str, parser_name: str, parser_version: str) -> UUID:
    run = models.IngestionRun(
        domain_id=domain_id, parser_name=parser_name, parser_version=parser_version
    )
    session.add(run)
    session.flush()
    return run.id


def finish_run(
    session: Session,
    run_id: UUID,
    *,
    error: str | None = None,
    version: UUID | None = None,
    stats: dict[str, Any] | None = None,
) -> None:
    session.execute(
        update(models.IngestionRun)
        .where(models.IngestionRun.id == run_id)
        .values(
            status="failed" if error else "succeeded",
            error=error,
            document_version_id=version,
            stats=stats or {},
            finished_at=datetime.now(UTC),
        )
    )


def last_successful_stats(session: Session, version: UUID) -> dict[str, Any] | None:
    """Stats (the QA report) of the latest successful ingestion of a version."""
    return session.scalar(
        select(models.IngestionRun.stats)
        .where(
            models.IngestionRun.document_version_id == version,
            models.IngestionRun.status == "succeeded",
        )
        .order_by(models.IngestionRun.started_at.desc())
        .limit(1)
    )
