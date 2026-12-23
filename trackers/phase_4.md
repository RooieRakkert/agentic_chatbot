# Phase 4 — Hybrid retrieval & enrichment

**Goal:** retrieval that handles exact identifiers, everyday phrasing and Dutch legal vocabulary: vector + full-text + exact match, fused with RRF, optionally reranked and expanded to parent context — every step justified by Phase 3 numbers.
**Depends on:** Phase 2, Phase 3
**Blueprint refs:** §8.6–8.7, §10, §13.5, Milestone 3

> **Extensibility checkpoint:** vocabulary, synonyms, abbreviations, FTS language config and identifier patterns come from the domain pack; retrieval config can be overridden per domain in `domain.yaml`; no retrieval code knows what a CAO is.

---

## Contract step

- [x] P4.0.1 Retrieval config model (blueprint §10.2) with defaults in `configs/retrieval.yaml` + per-domain overrides — `RetrievalConfig` (contracts) with defaults in settings (`KP_RETRIEVAL__*`) and per-domain `retrieval:` overrides in `domain.yaml`; no separate configs file
- [x] P4.0.2 Each retrieval stage is a function `list[Evidence] -> list[Evidence]` or `query -> list[Evidence]`, composed by one pipeline function — stages in `retrieval/search.py`, `fusion.py`, `rerank.py`, `query.py`, composed by `HybridRetriever`
- [x] ~~P4.0.3 Migration: `textsearch` tsvector column + GIN index, `chunk_terms`, `cross_references`~~ no migration: lexemes come from `to_tsvector` per query, BM25 is an in-memory index per domain (ADR-004); a stored tsvector/GIN index only when scale needs it

## Workstream A — Lexical & exact search  *(owns: `retrieval/lexical.py`, `retrieval/exact.py`)*

- [x] P4.A.1 Postgres FTS with language from domain config (`dutch` for CAO); test stemming/stop-words on CAO terms — `text_search_config: dutch` from the pack; Dutch stemming checked on CAO terms
- [ ] P4.A.2 Exact-match path: section identifiers, defined terms, percentages/amounts/dates — identifiers done (references, Phase 2); amounts and percentages are found as BM25 tokens; a dedicated path is open until a gold case needs it
- [x] P4.A.3 Evaluate a real BM25 alternative only if FTS underperforms (otherwise strike through) — done: `ts_rank` has no IDF and underperformed (lexical hit@1 0.21), BM25 0.68 — ADR-004

## Workstream B — Enrichment  *(owns: `ingestion/enrichment.py`, `domains/cao_ziekenhuizen/vocabulary.yaml`)*

- [x] P4.B.1 Generic vocabulary loader (synonyms, abbreviations) from domain pack — `vocabulary.yaml` loaded into `DomainConfig.vocabulary`, validated
- [x] P4.B.2 CAO vocabulary: everyday ↔ formal terms (kerst → feestdag, extra betaald → toeslag, …) — 63 term groups; reviewed and approved by Bouke on 2026-12-17
- [ ] P4.B.3 Numeric/date/percentage entity extraction into `chunk_terms` (provenance: extracted vs inferred) — deferred: no failing gold case needs it
- [ ] P4.B.4 Cross-reference extraction ("zie artikel …") using domain identifier patterns — deferred: no failing gold case needs it

## Workstream C — Fusion, reranking, expansion  *(owns: `retrieval/fusion.py`, `retrieval/rerank.py`, `retrieval/expansion.py`)*

- [x] P4.C.1 Reciprocal Rank Fusion
- [x] P4.C.2 `Reranker` protocol + cross-encoder implementation (TEI or managed) — local sentence-transformers cross-encoder, off by default (CPU latency, ADR-004)
- [x] P4.C.3 Parent / adjacent-section expansion within token budget — `retrieval.parent_context`, on for the CAO: facts (judge) dev 0.94 → 0.98, unsupported claims 9.6% → 6.3% (ADR-003)
- [x] P4.C.4 Dedup + evidence diversity rules — dedup across exact and fused results; no diversity rule yet (no measured need)

## Workstream D — Query processing  *(owns: `retrieval/query.py`)*

- [x] P4.D.1 Query expansion with domain vocabulary (original query always kept)
- [ ] P4.D.2 Conservative LLM query rewriting behind a flag; keeps identifiers unchanged; logs original + rewrites — deferred: vocabulary expansion closed most gaps without an extra LLM call

## Integration & experiments

- [x] P4.I.1 Wire the full hybrid pipeline behind config flags
- [x] P4.I.2 Experiments on validation split: vector-only, lexical-only, hybrid RRF, +rerank, +expansion, +rewriting, chunking variants (structural vs fixed window) — done for vector / lexical / hybrid / vocabulary / two rerankers (ADR-004); chunking: paragraph vs article chunks vs parent context (ADR-003); fixed windows not tried (they break article/lid citations)
- [x] P4.I.3 Latency per stage recorded alongside quality — retrieval and answer latency p50/p95 in every report; per-stage timings in debug logs
- [x] P4.I.4 Choose default config; write ADR-003 (chunking) and ADR-004 (hybrid + RRF) with the numbers — ADR-003 and ADR-004 written; default: hybrid + vocabulary + parent context, no reranker
- [x] ~~P4.I.5 HNSW index only if measurements show a need; compare recall before/after~~ not needed: the exact vector scan over ~1,000 chunks is part of a 120 ms retrieval
- [ ] P4.I.6 Wrong answer: "25-jarig dienstjubileum" misses the gratification in article 7.1.11 (seen in the chat on 2026-12-23, cause not yet known). The locked test split has this question (cao-063): add a differently worded dev case and tune on that
- [ ] P4.I.7 Incomplete answer: the sick-child question leaves out short-term care leave (kortdurend zorgverlof) (seen in the chat on 2026-12-23, cause not yet known)

---

## Acceptance criteria

- [x] Vector-only, lexical-only and hybrid can be compared on fixed queries with one command
- [x] Article-number and exact-term queries behave predictably
- [x] Results keep complete provenance
- [x] The chosen default has documented metric and latency results
- [x] **Extensibility checkpoint** ticked

---

## Notes

Results and the decision: [ADR-004](../docs/adr/004-hybrid-retrieval.md). Default: hybrid
(vector + BM25 with the domain vocabulary, RRF), no reranker. Top-8 hit rate: dev 0.909 → 0.970,
validation 0.857 → 0.893, at 131 ms p50. The bge cross-encoder gives the best ranking (dev MRR
0.929) but costs 4 s on CPU; turn it on when it can share the GPU.

Parent context (ADR-003) then raised the share of expected facts in answers (judge) to 0.975 on
dev and 0.909 on validation, with unsupported claims down to about 6%.

Deferred, because no measured failure needs them yet: a dedicated exact path for amounts
(P4.A.2), entity and cross-reference extraction (P4.B.3/B.4), LLM query rewriting (P4.D.2).
