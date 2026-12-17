"""The three ways to find candidate chunks. Each returns chunk ids, best first."""

import re
from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from knowledge_platform.contracts import DomainConfig
from knowledge_platform.db import models
from knowledge_platform.retrieval.bm25 import Bm25Indexes, query_terms
from knowledge_platform.retrieval.common import DESCENDANTS_SQL, answerable, searchable_chunks


def cited_references(query: str, domain: DomainConfig) -> list[tuple[str, str]]:
    """(level, label) of each section the text cites by identifier (domain `references`), in
    the order cited, without repeats."""
    found = [
        (reference.level, match["label"].lower())
        for reference in domain.references
        for match in re.finditer(reference.pattern, query)
    ]
    return sorted(set(found), key=found.index)


def exact_search(session: Session, query: str, domain: DomainConfig, on_date: date) -> list[UUID]:
    """Chunks of the sections the question cites by identifier, in document order."""
    return section_chunks(session, cited_references(query, domain), domain, on_date)


def section_chunks(
    session: Session, wanted: list[tuple[str, str]], domain: DomainConfig, on_date: date
) -> list[UUID]:
    """Chunks of the given (level, label) sections, in document order. A section's whole subtree
    counts: an article often has no chunk of its own, only its paragraphs do."""
    if not wanted:
        return []
    version = models.DocumentVersion
    found_ids = list(
        session.scalars(
            select(models.Section.id)
            .join(version, version.id == models.Section.document_version_id)
            .join(models.Document, models.Document.id == version.document_id)
            .where(
                models.Document.domain_id == domain.id,
                answerable(domain.id, on_date),
                or_(
                    *(
                        and_(
                            models.Section.level == level, func.lower(models.Section.label) == label
                        )
                        for level, label in wanted
                    )
                ),
            )
        )
    )
    return subtree_chunks(session, found_ids, domain, on_date)


def subtree_chunks(
    session: Session, section_ids: list[UUID], domain: DomainConfig, on_date: date
) -> list[UUID]:
    """Searchable chunks of the given sections and everything under them, in document order."""
    if not section_ids:
        return []
    subtree = session.scalars(DESCENDANTS_SQL, {"ids": section_ids}).all()
    return list(
        session.scalars(
            searchable_chunks(domain.id, on_date)
            .where(models.Section.id.in_(subtree))
            .order_by(models.Section.position)
        )
    )


def vector_search(
    session: Session,
    query_vector: list[float],
    model: str,
    domain: DomainConfig,
    on_date: date,
    limit: int,
) -> list[UUID]:
    """Nearest chunks by cosine distance (exact scan; no ANN index needed at this size)."""
    distance = models.ChunkEmbedding.embedding.cosine_distance(query_vector)
    return list(
        session.scalars(
            searchable_chunks(domain.id, on_date)
            .join(models.ChunkEmbedding, models.ChunkEmbedding.chunk_id == models.Chunk.id)
            .where(models.ChunkEmbedding.model == model)
            .order_by(distance)
            .limit(limit)
        )
    )


def lexical_search(
    session: Session,
    indexes: Bm25Indexes,
    query: str,
    text_search_config: str,
    domain: DomainConfig,
    on_date: date,
    limit: int,
) -> list[UUID]:
    """Chunks sharing (stemmed) words with the query, ranked by BM25. Any query word may
    match: questions are sentences, not keyword lists."""
    terms = query_terms(session, query, text_search_config)
    if not terms:
        return []
    allowed = set(session.scalars(searchable_chunks(domain.id, on_date)))
    return indexes.get(session, domain.id, text_search_config).search(terms, allowed, limit)
