"""The retriever: exact references first, then vector and/or lexical search fused with RRF,
optionally reranked. Every stage is switched by RetrievalConfig (blueprint §10)."""

import logging
import time
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import (
    DomainConfig,
    Embedder,
    Evidence,
    RetrievalConfig,
    SearchMode,
    SectionRef,
    SectionView,
    VersionInfo,
)
from knowledge_platform.db import models
from knowledge_platform.observability.metrics import RETRIEVAL_EMPTY, RETRIEVAL_STAGE
from knowledge_platform.observability.tracing import record_stage
from knowledge_platform.retrieval.bm25 import Bm25Indexes
from knowledge_platform.retrieval.common import (
    DESCENDANTS_SQL,
    answerable,
    evidence_rows,
    section_paths,
)
from knowledge_platform.retrieval.fusion import reciprocal_rank_fusion
from knowledge_platform.retrieval.query import expand_query
from knowledge_platform.retrieval.rerank import Reranker, rerankers
from knowledge_platform.retrieval.search import (
    exact_search,
    lexical_search,
    section_chunks,
    subtree_chunks,
    vector_search,
)

logger = logging.getLogger(__name__)

# Exact references rank above everything and always pass the evidence threshold.
EXACT_MATCH_SCORE = 1.0


class HybridRetriever:
    def __init__(self, sessions: sessionmaker[Session], embedder: Embedder) -> None:
        self.sessions = sessions
        self.embedder = embedder
        self._rerankers: dict[str, Reranker] = {}
        self._bm25 = Bm25Indexes()

    def retrieve(
        self, query: str, domain: DomainConfig, *, on_date: date, config: RetrievalConfig
    ) -> list[Evidence]:
        timings: dict[str, float] = {}

        def timed[T](stage: str, result: T, started: float) -> T:
            timings[stage] = round((time.perf_counter() - started) * 1000, 1)
            found = len(result) if isinstance(result, list) else None
            record_stage(f"retrieval.{stage}", started, **{"retrieval.results": found})
            RETRIEVAL_STAGE.labels(stage).observe(time.perf_counter() - started)
            return result

        started = time.perf_counter()
        vector = timed("embed", self.embedder.embed_query(query), started)
        with self.sessions() as session:
            started = time.perf_counter()
            exact = timed("exact", exact_search(session, query, domain, on_date), started)
            rankings: list[list[UUID]] = []
            if config.mode in (SearchMode.VECTOR, SearchMode.HYBRID):
                started = time.perf_counter()
                found = vector_search(
                    session, vector, self.embedder.model_name, domain, on_date, config.candidates
                )
                rankings.append(timed("vector", found, started))
            if config.mode in (SearchMode.LEXICAL, SearchMode.HYBRID):
                started = time.perf_counter()
                text = expand_query(query, domain.vocabulary) if config.query_expansion else query
                found = lexical_search(
                    session,
                    self._bm25,
                    text,
                    config.text_search_config,
                    domain,
                    on_date,
                    config.candidates,
                )
                rankings.append(timed("lexical", found, started))
            ranked = [
                chunk_id
                for chunk_id in reciprocal_rank_fusion(rankings, config.rrf_k)
                if chunk_id not in exact
            ]

            head = exact + ranked[: max(config.k, config.rerank_candidates)]
            rows = evidence_rows(session, head, vector, self.embedder.model_name)
            if config.reranker is not None:
                started = time.perf_counter()
                reranked = self._rerank(
                    config.reranker, query, ranked, rows, config.rerank_candidates
                )
                ranked = timed("rerank", reranked, started)
            chosen = (exact + ranked)[: config.k]
            paths = section_paths(session, [rows[c].section_id for c in chosen], domain)
        logger.debug("retrieval timings (ms): %s", timings)
        if not chosen:
            RETRIEVAL_EMPTY.labels(domain.id).inc()
        return [
            _evidence(
                rows[chunk_id],
                paths,
                EXACT_MATCH_SCORE if chunk_id in exact else float(rows[chunk_id].similarity or 0),
            )
            for chunk_id in chosen
        ]

    def with_parent_context(self, evidence: list[Evidence], domain: DomainConfig) -> list[Evidence]:
        """Each passage replaced by its parent (e.g. a paragraph by its whole article), keeping
        rank and score; passages sharing a parent merge into the first. Passages without a
        parent stay as they are."""
        with self.sessions() as session:
            children = evidence_rows(session, [e.chunk_id for e in evidence])
            parent_ids = [r.parent_chunk_id for r in children.values() if r.parent_chunk_id]
            parents = evidence_rows(session, parent_ids)
            paths = section_paths(session, [r.section_id for r in parents.values()], domain)
        expanded: list[Evidence] = []
        seen: set[UUID] = set()
        for item in evidence:
            parent_id = children[item.chunk_id].parent_chunk_id
            if parent_id is None:
                expanded.append(item)
            elif parent_id not in seen:
                seen.add(parent_id)
                expanded.append(_evidence(parents[parent_id], paths, item.score))
        return expanded

    def section(
        self, level: str, label: str, domain: DomainConfig, *, on_date: date
    ) -> list[Evidence]:
        """The passages of one section (with its subsections) valid on `on_date`, in document
        order; empty if there is no such section."""
        with self.sessions() as session:
            ids = section_chunks(session, [(level, label.lower())], domain, on_date)
            rows = evidence_rows(session, ids)
            paths = section_paths(session, [r.section_id for r in rows.values()], domain)
        return [_evidence(rows[i], paths, EXACT_MATCH_SCORE) for i in ids]

    def sections_by_id(
        self, section_ids: list[UUID], domain: DomainConfig, *, on_date: date
    ) -> list[Evidence]:
        """The passages of the given sections (with subsections) valid on `on_date`."""
        with self.sessions() as session:
            ids = subtree_chunks(session, section_ids, domain, on_date)
            rows = evidence_rows(session, ids)
            paths = section_paths(session, [r.section_id for r in rows.values()], domain)
        return [_evidence(rows[i], paths, EXACT_MATCH_SCORE) for i in ids]

    def section_view(self, section_id: UUID, domain: DomainConfig) -> SectionView | None:
        """A stored section and all its subsections as one text; None outside the domain."""
        with self.sessions() as session:
            found = session.execute(
                select(models.Section, models.DocumentVersion, models.Document.title)
                .join(
                    models.DocumentVersion,
                    models.DocumentVersion.id == models.Section.document_version_id,
                )
                .join(models.Document, models.Document.id == models.DocumentVersion.document_id)
                .where(models.Section.id == section_id, models.Document.domain_id == domain.id)
            ).first()
            if found is None:
                return None
            section, version, title = found
            subtree = session.scalars(DESCENDANTS_SQL, {"ids": [section_id]}).all()
            parts = session.scalars(
                select(models.Section)
                .where(models.Section.id.in_(subtree))
                .order_by(models.Section.position)
            ).all()
            path = section_paths(session, [section_id], domain)[section_id]
        text = "\n\n".join(
            "\n".join(
                line
                for line in (
                    " ".join(p for p in (part.label, part.title) if p),
                    part.normalised_text,
                )
                if line
            )
            for part in parts
        )
        return SectionView(
            id=section.id,
            document_title=title,
            version_label=version.version_label,
            section_path=path,
            text=text,
            page_start=section.page_start,
            source_url=version.source_url,
        )

    def versions(self, domain: DomainConfig, on_date: date) -> list[VersionInfo]:
        """The document versions valid on `on_date`; never extrapolated past their validity."""
        with self.sessions() as session:
            rows = session.execute(
                select(models.Document.title, models.DocumentVersion)
                .join(
                    models.DocumentVersion, models.DocumentVersion.document_id == models.Document.id
                )
                .where(models.Document.domain_id == domain.id, answerable(domain.id, on_date))
                .order_by(models.Document.title)
            ).all()
        return [
            VersionInfo(
                document_title=title,
                version_label=v.version_label,
                valid_from=v.valid_from,
                valid_until=v.valid_until,
            )
            for title, v in rows
        ]

    def _rerank(
        self, name: str, query: str, ranked: list[UUID], rows: dict[UUID, Any], depth: int
    ) -> list[UUID]:
        if name not in self._rerankers:
            self._rerankers[name] = rerankers.create(name)
        head = ranked[:depth]
        scores = self._rerankers[name].scores(query, [rows[c].text for c in head])
        order = sorted(range(len(head)), key=lambda i: -scores[i])
        return [head[i] for i in order] + ranked[depth:]


def _evidence(row: Any, paths: dict[UUID, list[SectionRef]], score: float) -> Evidence:
    return Evidence(
        chunk_id=row.chunk_id,
        section_id=row.section_id,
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
