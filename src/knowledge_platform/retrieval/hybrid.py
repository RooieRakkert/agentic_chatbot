"""The retriever: exact references first, then vector and/or lexical search fused with RRF,
optionally reranked. Every stage is switched by RetrievalConfig (blueprint §10)."""

import logging
import time
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import (
    DomainConfig,
    Embedder,
    Evidence,
    RetrievalConfig,
    SearchMode,
)
from knowledge_platform.retrieval.bm25 import Bm25Indexes
from knowledge_platform.retrieval.common import evidence_rows, section_paths
from knowledge_platform.retrieval.fusion import reciprocal_rank_fusion
from knowledge_platform.retrieval.query import expand_query
from knowledge_platform.retrieval.rerank import Reranker, rerankers
from knowledge_platform.retrieval.search import exact_search, lexical_search, vector_search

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
                score=EXACT_MATCH_SCORE if row.chunk_id in exact else float(row.similarity or 0),
            )
            for row in (rows[chunk_id] for chunk_id in chosen)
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
