"""Exact (no index) pgvector search, plus a direct lookup when the question cites a section.

Filters are enforced in SQL, server-side: only the domain's own child chunks, only from
document versions valid on the question date.
"""

import re
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, Select, and_, func, or_, select, text
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import ChunkRole, DomainConfig, Embedder, Evidence, SectionRef
from knowledge_platform.db import models

# Exact references rank above every vector hit (cosine similarity is at most 1).
EXACT_MATCH_SCORE = 1.0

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


class VectorRetriever:
    def __init__(self, sessions: sessionmaker[Session], embedder: Embedder) -> None:
        self.sessions = sessions
        self.embedder = embedder

    def retrieve(
        self, query: str, domain: DomainConfig, *, on_date: date, k: int
    ) -> list[Evidence]:
        with self.sessions() as session:
            rows = self._exact(session, query, domain, on_date)
            seen = {row.chunk_id for row, _ in rows}
            for row, score in self._vector(session, query, domain, on_date, k):
                if row.chunk_id not in seen and len(rows) < k:
                    rows.append((row, score))
            paths = section_paths(session, [row.section_id for row, _ in rows], domain)
        return [
            Evidence(
                chunk_id=row.chunk_id,
                document_version_id=row.document_version_id,
                document_title=row.document_title,
                version_label=row.version_label,
                section_path=paths[row.section_id],
                text=row.text,
                page_start=row.page_start,
                page_end=row.page_end,
                source_url=row.source_url,
                score=score,
            )
            for row, score in rows[:k]
        ]

    def _vector(
        self, session: Session, query: str, domain: DomainConfig, on_date: date, k: int
    ) -> list[tuple[Row[Any], float]]:
        vector = self.embedder.embed_query(query)
        distance = models.ChunkEmbedding.embedding.cosine_distance(vector)
        statement = (
            _evidence_query(domain.id, on_date)
            .add_columns(distance.label("distance"))
            .join(models.ChunkEmbedding, models.ChunkEmbedding.chunk_id == models.Chunk.id)
            .where(models.ChunkEmbedding.model == self.embedder.model_name)
            .order_by(distance)
            .limit(k)
        )
        return [(row, 1.0 - row.distance) for row in session.execute(statement)]

    def _exact(
        self, session: Session, query: str, domain: DomainConfig, on_date: date
    ) -> list[tuple[Row[Any], float]]:
        wanted = [
            (reference.level, found["label"].lower())
            for reference in domain.references
            for found in re.finditer(reference.pattern, query)
        ]
        if not wanted:
            return []
        matches = or_(
            *(
                and_(models.Section.level == level, func.lower(models.Section.label) == label)
                for level, label in wanted
            )
        )
        # Match sections directly: a cited article often has no chunk of its own, only its
        # paragraphs do.
        version = models.DocumentVersion
        found_ids = list(
            session.scalars(
                select(models.Section.id)
                .join(version, version.id == models.Section.document_version_id)
                .join(models.Document, models.Document.id == version.document_id)
                .where(models.Document.domain_id == domain.id, _valid_on(on_date), matches)
            )
        )
        if not found_ids:
            return []
        subtree = session.scalars(DESCENDANTS_SQL, {"ids": found_ids}).all()
        statement = (
            _evidence_query(domain.id, on_date)
            .where(models.Section.id.in_(subtree))
            .order_by(models.Section.position)
        )
        return [(row, EXACT_MATCH_SCORE) for row in session.execute(statement)]


def _evidence_query(domain_id: str, on_date: date) -> Select[*tuple[Any, ...]]:
    """Searchable chunks of a domain in versions valid on `on_date`, with citation fields."""
    version = models.DocumentVersion
    return (
        select(
            models.Chunk.id.label("chunk_id"),
            models.Chunk.text,
            models.Chunk.page_start,
            models.Chunk.page_end,
            models.Chunk.section_id,
            models.Chunk.document_version_id,
            models.Document.title.label("document_title"),
            version.version_label,
            version.source_url,
        )
        .join(models.Section, models.Section.id == models.Chunk.section_id)
        .join(version, version.id == models.Chunk.document_version_id)
        .join(models.Document, models.Document.id == version.document_id)
        .where(
            models.Chunk.domain_id == domain_id,
            models.Chunk.role == ChunkRole.CHILD,
            _valid_on(on_date),
        )
    )


def _valid_on(on_date: date) -> ColumnElement[bool]:
    version = models.DocumentVersion
    return and_(
        version.valid_from <= on_date,
        or_(version.valid_until.is_(None), version.valid_until >= on_date),
    )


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
