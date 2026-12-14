# Phase 4 — Hybrid retrieval & enrichment

**Goal:** retrieval that handles exact identifiers, everyday phrasing and Dutch legal vocabulary: vector + full-text + exact match, fused with RRF, optionally reranked and expanded to parent context — every step justified by Phase 3 numbers.
**Depends on:** Phase 2, Phase 3
**Blueprint refs:** §8.6–8.7, §10, §13.5, Milestone 3

> **Extensibility checkpoint:** vocabulary, synonyms, abbreviations, FTS language config and identifier patterns come from the domain pack; retrieval config can be overridden per domain in `domain.yaml`; no retrieval code knows what a CAO is.

---

## Contract step

- [ ] P4.0.1 Retrieval config model (blueprint §10.2) with defaults in `configs/retrieval.yaml` + per-domain overrides
- [ ] P4.0.2 Each retrieval stage is a function `list[Evidence] -> list[Evidence]` or `query -> list[Evidence]`, composed by one pipeline function
- [ ] P4.0.3 Migration: `textsearch` tsvector column + GIN index, `chunk_terms`, `cross_references`

## Workstream A — Lexical & exact search  *(owns: `retrieval/lexical.py`, `retrieval/exact.py`)*

- [ ] P4.A.1 Postgres FTS with language from domain config (`dutch` for CAO); test stemming/stop-words on CAO terms
- [ ] P4.A.2 Exact-match path: section identifiers, defined terms, percentages/amounts/dates
- [ ] P4.A.3 Evaluate a real BM25 alternative only if FTS underperforms (otherwise strike through)

## Workstream B — Enrichment  *(owns: `ingestion/enrichment.py`, `domains/cao_ziekenhuizen/vocabulary.yaml`)*

- [ ] P4.B.1 Generic vocabulary loader (synonyms, abbreviations) from domain pack
- [ ] P4.B.2 CAO vocabulary: everyday ↔ formal terms (kerst → feestdag, extra betaald → toeslag, …)
- [ ] P4.B.3 Numeric/date/percentage entity extraction into `chunk_terms` (provenance: extracted vs inferred)
- [ ] P4.B.4 Cross-reference extraction ("zie artikel …") using domain identifier patterns

## Workstream C — Fusion, reranking, expansion  *(owns: `retrieval/fusion.py`, `retrieval/rerank.py`, `retrieval/expansion.py`)*

- [ ] P4.C.1 Reciprocal Rank Fusion
- [ ] P4.C.2 `Reranker` protocol + cross-encoder implementation (TEI or managed)
- [ ] P4.C.3 Parent / adjacent-section expansion within token budget
- [ ] P4.C.4 Dedup + evidence diversity rules

## Workstream D — Query processing  *(owns: `retrieval/query.py`)*

- [ ] P4.D.1 Query expansion with domain vocabulary (original query always kept)
- [ ] P4.D.2 Conservative LLM query rewriting behind a flag; keeps identifiers unchanged; logs original + rewrites

## Integration & experiments

- [ ] P4.I.1 Wire the full hybrid pipeline behind config flags
- [ ] P4.I.2 Experiments on validation split: vector-only, lexical-only, hybrid RRF, +rerank, +expansion, +rewriting, chunking variants (structural vs fixed window)
- [ ] P4.I.3 Latency per stage recorded alongside quality
- [ ] P4.I.4 Choose default config; write ADR-003 (chunking) and ADR-004 (hybrid + RRF) with the numbers
- [ ] P4.I.5 HNSW index only if measurements show a need; compare recall before/after

---

## Acceptance criteria

- [ ] Vector-only, lexical-only and hybrid can be compared on fixed queries with one command
- [ ] Article-number and exact-term queries behave predictably
- [ ] Results keep complete provenance
- [ ] The chosen default has documented metric and latency results
- [ ] **Extensibility checkpoint** ticked
