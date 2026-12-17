"""BM25 over the domain's searchable chunks, with Postgres doing the language work.

Postgres full-text ranking (ts_rank) has no inverse document frequency, so in a corpus where
words like "employee" occur in every passage, a question's common words drown its rare,
telling ones. BM25 weighs each word by its rarity. Postgres still tokenises, stems and removes
stop words (`to_tsvector` with the domain's text search configuration); the index is a small
in-memory table per domain, rebuilt when the domain's chunks change.
"""

import math
from collections import Counter
from dataclasses import dataclass
from threading import Lock
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from knowledge_platform.contracts import ChunkRole
from knowledge_platform.db import models

K1 = 1.2  # term-frequency saturation
B = 0.75  # length normalisation

TERMS_SQL = text("""
-- The first line of a chunk is its heading path: counted twice, so headings weigh more.
SELECT c.id, t.lexeme, coalesce(array_length(t.positions, 1), 1) AS tf
FROM chunks c, unnest(to_tsvector(
    CAST(:config AS regconfig), split_part(c.text, chr(10), 1) || ' ' || c.text
)) AS t
WHERE c.domain_id = :domain AND c.role = :role
""")


@dataclass(frozen=True)
class Bm25Index:
    term_freqs: dict[UUID, Counter[str]]
    lengths: dict[UUID, int]
    document_freqs: Counter[str]
    average_length: float

    @classmethod
    def build(cls, session: Session, domain_id: str, text_search_config: str) -> "Bm25Index":
        term_freqs: dict[UUID, Counter[str]] = {}
        params = {"config": text_search_config, "domain": domain_id, "role": ChunkRole.CHILD}
        for chunk_id, lexeme, tf in session.execute(TERMS_SQL, params):
            term_freqs.setdefault(chunk_id, Counter())[lexeme] = tf
        lengths = {chunk_id: sum(tfs.values()) for chunk_id, tfs in term_freqs.items()}
        document_freqs: Counter[str] = Counter()
        for tfs in term_freqs.values():
            document_freqs.update(tfs.keys())
        average = sum(lengths.values()) / len(lengths) if lengths else 0.0
        return cls(term_freqs, lengths, document_freqs, average)

    def search(self, terms: list[str], allowed: set[UUID], limit: int) -> list[UUID]:
        """Allowed chunks containing any of `terms`, best BM25 score first."""
        n = len(self.term_freqs)
        idf = {
            term: math.log(1 + (n - df + 0.5) / (df + 0.5))
            for term in set(terms)
            if (df := self.document_freqs.get(term, 0))
        }
        scores: dict[UUID, float] = {}
        for chunk_id in allowed:
            tfs = self.term_freqs.get(chunk_id)
            if not tfs:
                continue
            norm = K1 * (1 - B + B * self.lengths[chunk_id] / self.average_length)
            score = sum(
                weight * tfs[term] * (K1 + 1) / (tfs[term] + norm)
                for term, weight in idf.items()
                if term in tfs
            )
            if score > 0:
                scores[chunk_id] = score
        return sorted(scores, key=lambda chunk_id: (-scores[chunk_id], str(chunk_id)))[:limit]


class Bm25Indexes:
    """One index per (domain, text search configuration), rebuilt when the chunks change."""

    def __init__(self) -> None:
        self._indexes: dict[tuple[str, str], tuple[object, Bm25Index]] = {}
        self._lock = Lock()

    def get(self, session: Session, domain_id: str, text_search_config: str) -> Bm25Index:
        # Chunks are only ever inserted or deleted, never edited: count + newest creation time is
        # a cheap, reliable fingerprint of the domain's chunk set.
        fingerprint = tuple(
            session.execute(
                select(func.count(), func.max(models.Chunk.created_at)).where(
                    models.Chunk.domain_id == domain_id
                )
            ).one()
        )
        key = (domain_id, text_search_config)
        with self._lock:
            cached = self._indexes.get(key)
            if cached is None or cached[0] != fingerprint:
                cached = (fingerprint, Bm25Index.build(session, domain_id, text_search_config))
                self._indexes[key] = cached
            return cached[1]


def query_terms(session: Session, query: str, text_search_config: str) -> list[str]:
    """The query's lexemes, normalised exactly like the indexed text."""
    lexemes: list[str] | None = session.scalar(
        select(func.tsvector_to_array(func.to_tsvector(text_search_config, query)))
    )
    return lexemes or []
