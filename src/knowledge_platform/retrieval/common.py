"""SQL shared by the search stages. Filters are enforced in SQL, server-side: only the domain's
own child chunks, only from document versions valid on the question date."""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, exists, null, or_, select, text
from sqlalchemy.orm import Session

from knowledge_platform.contracts import ChunkRole, DomainConfig, SectionRef
from knowledge_platform.db import models

# All ancestors of the given sections, outermost last; one query for a whole result list.
ANCESTORS_SQL = text("""
WITH RECURSIVE up AS (
    SELECT id AS start_id, id, parent_id, level, label, title, 0 AS depth
    FROM sections WHERE id = ANY(:ids)
    UNION ALL
    SELECT up.start_id, s.id, s.parent_id, s.level, s.label, s.title, up.depth + 1
    FROM sections s JOIN up ON s.id = up.parent_id
)
SELECT start_id, level, label, title FROM up ORDER BY start_id, depth DESC
""")

# A section and everything under it.
DESCENDANTS_SQL = text("""
WITH RECURSIVE down AS (
    SELECT id FROM sections WHERE id = ANY(:ids)
    UNION ALL
    SELECT s.id FROM sections s JOIN down ON s.parent_id = down.id
)
SELECT id FROM down
""")


def searchable_chunks(domain_id: str, on_date: date) -> Select[UUID]:
    """Ids of the domain's searchable chunks in versions valid on `on_date`; stages add to it."""
    return (
        select(models.Chunk.id)
        .join(models.Section, models.Section.id == models.Chunk.section_id)
        .join(models.DocumentVersion, models.DocumentVersion.id == models.Chunk.document_version_id)
        .where(
            models.Chunk.domain_id == domain_id,
            models.Chunk.role == ChunkRole.CHILD,
            answerable(domain_id, on_date),
        )
    )


def answerable(domain_id: str, on_date: date) -> ColumnElement[bool]:
    """Document versions that may answer: valid on `on_date` and, once the domain has a
    published corpus release (blueprint §20.3), part of that release."""
    version = models.DocumentVersion
    release = models.CorpusRelease
    published = and_(release.domain_id == domain_id, release.status == "published")
    in_release = (
        select(models.corpus_release_versions.c.document_version_id)
        .join(release, release.id == models.corpus_release_versions.c.corpus_release_id)
        .where(published)
    )
    return and_(
        version.valid_from <= on_date,
        or_(version.valid_until.is_(None), version.valid_until >= on_date),
        or_(~exists().where(published), version.id.in_(in_release)),
    )


def evidence_rows(
    session: Session,
    chunk_ids: list[UUID],
    query_vector: list[float] | None = None,
    model: str = "",
) -> dict[UUID, Any]:
    """Citation fields of the given chunks, and their cosine similarity to the query
    (None without a query, or for a chunk without an embedding from `model`)."""
    version = models.DocumentVersion
    embedding = models.ChunkEmbedding
    similarity = (
        1 - embedding.embedding.cosine_distance(query_vector)
        if query_vector is not None
        else null()
    )
    statement = (
        select(
            models.Chunk.id.label("chunk_id"),
            models.Chunk.text,
            models.Chunk.page_start,
            models.Chunk.page_end,
            models.Chunk.section_id,
            models.Chunk.document_version_id,
            models.Chunk.parent_chunk_id,
            models.Document.title.label("document_title"),
            version.version_label,
            version.source_url,
            similarity.label("similarity"),
        )
        .join(version, version.id == models.Chunk.document_version_id)
        .join(models.Document, models.Document.id == version.document_id)
        .outerjoin(embedding, and_(embedding.chunk_id == models.Chunk.id, embedding.model == model))
        .where(models.Chunk.id.in_(chunk_ids))
    )
    return {row.chunk_id: row for row in session.execute(statement)}


def section_paths(
    session: Session, section_ids: list[UUID], domain: DomainConfig
) -> dict[UUID, list[SectionRef]]:
    paths: dict[UUID, list[SectionRef]] = {section_id: [] for section_id in section_ids}
    for start_id, level, label, title in session.execute(ANCESTORS_SQL, {"ids": section_ids}):
        paths[start_id].append(
            SectionRef(
                level=level, display_name=domain.display_name(level), label=label, title=title
            )
        )
    return paths
