"""Corpus releases (blueprint §20.3): which document versions a domain answers from, versioned
separately from the application. Once a domain has a published release, retrieval uses only
its versions; publishing another retires the previous one, which stays available to roll back
to."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.db import models


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class ReleaseInfo:
    label: str
    status: str
    created_at: datetime
    published_at: datetime | None
    manifest: dict[str, Any]


def create(
    sessions: sessionmaker[Session],
    domain_id: str,
    label: str,
    *,
    embedding_model: str,
    notes: str = "",
) -> ReleaseInfo:
    """A draft release of all current document versions of the domain, with a manifest of what
    went into them: checksums, parser, chunk and embedding counts, the latest ingestion runs."""
    with sessions.begin() as session:
        if session.scalar(
            select(models.CorpusRelease.id).where(
                models.CorpusRelease.domain_id == domain_id, models.CorpusRelease.label == label
            )
        ):
            raise ReleaseError(f"release '{label}' already exists for {domain_id}")
        versions = session.execute(
            select(models.DocumentVersion, models.Document.title)
            .join(models.Document, models.Document.id == models.DocumentVersion.document_id)
            .where(models.Document.domain_id == domain_id)
            .order_by(models.DocumentVersion.valid_from)
        ).all()
        if not versions:
            raise ReleaseError(f"{domain_id} has no ingested documents")
        manifest = {
            "embedding_model": embedding_model,
            "notes": notes,
            "versions": [
                _version_manifest(session, v, title, embedding_model) for v, title in versions
            ],
        }
        release = models.CorpusRelease(domain_id=domain_id, label=label, notes=json.dumps(manifest))
        session.add(release)
        session.flush()
        session.execute(
            insert(models.corpus_release_versions),
            [{"corpus_release_id": release.id, "document_version_id": v.id} for v, _ in versions],
        )
        return _info(release)


def publish(sessions: sessionmaker[Session], domain_id: str, label: str) -> ReleaseInfo:
    """Make `label` the answering release; the one published before is retired."""
    with sessions.begin() as session:
        release = _get(session, domain_id, label)
        for current in _with_status(session, domain_id, "published"):
            current.status = "retired"
        release.status = "published"
        release.published_at = datetime.now(UTC)
        return _info(release)


def rollback(sessions: sessionmaker[Session], domain_id: str) -> ReleaseInfo:
    """Re-publish the most recently published retired release."""
    with sessions.begin() as session:
        retired = [r for r in _with_status(session, domain_id, "retired") if r.published_at]
        if not retired:
            raise ReleaseError(f"{domain_id} has no earlier published release to roll back to")
        previous = max(retired, key=lambda r: r.published_at or datetime.min.replace(tzinfo=UTC))
        label = previous.label
    return publish(sessions, domain_id, label)


def list_releases(sessions: sessionmaker[Session], domain_id: str) -> list[ReleaseInfo]:
    with sessions() as session:
        rows = session.scalars(
            select(models.CorpusRelease)
            .where(models.CorpusRelease.domain_id == domain_id)
            .order_by(models.CorpusRelease.created_at)
        ).all()
        return [_info(r) for r in rows]


def _version_manifest(
    session: Session, version: models.DocumentVersion, title: str, embedding_model: str
) -> dict[str, Any]:
    chunks = session.scalar(
        select(func.count()).where(models.Chunk.document_version_id == version.id)
    )
    embedded = session.scalar(
        select(func.count())
        .select_from(models.ChunkEmbedding)
        .join(models.Chunk, models.Chunk.id == models.ChunkEmbedding.chunk_id)
        .where(
            models.Chunk.document_version_id == version.id,
            models.ChunkEmbedding.model == embedding_model,
        )
    )
    return {
        "document": title,
        "version_label": version.version_label,
        "sha256": version.sha256,
        "parser_version": version.parser_version,
        "chunks": chunks,
        "embedded_chunks": embedded,
    }


def _get(session: Session, domain_id: str, label: str) -> models.CorpusRelease:
    release = session.scalar(
        select(models.CorpusRelease).where(
            models.CorpusRelease.domain_id == domain_id, models.CorpusRelease.label == label
        )
    )
    if release is None:
        raise ReleaseError(f"no release '{label}' for {domain_id}")
    return release


def _with_status(session: Session, domain_id: str, status: str) -> list[models.CorpusRelease]:
    return list(
        session.scalars(
            select(models.CorpusRelease).where(
                models.CorpusRelease.domain_id == domain_id, models.CorpusRelease.status == status
            )
        )
    )


def _info(release: models.CorpusRelease) -> ReleaseInfo:
    return ReleaseInfo(
        label=release.label,
        status=release.status,
        created_at=release.created_at,
        published_at=release.published_at,
        manifest=json.loads(release.notes or "{}"),
    )
