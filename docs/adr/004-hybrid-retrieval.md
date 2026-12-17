# ADR-004: Hybrid retrieval (vector + BM25, fused with RRF) with a domain vocabulary

**Status:** Accepted (Phase 4)

## Context
The Phase 3 baseline (vector search with e5 + exact article references) missed questions in
everyday wording that shares no words with the CAO text ("bijbaan" vs *nevenfuncties*, "werk
van mijn leidinggevende" vs *waarneming*). Gemma then abstained, which is safe but unhelpful.

## Decision
Retrieval is a chain of small stages, each switched by `RetrievalConfig` (defaults in
settings, overrides per domain in `domain.yaml` under `retrieval:`):

1. **Exact references** (domain `references` patterns): cited sections and their subtree, first.
2. **Vector search**: e5 cosine similarity, exact scan (no ANN index needed for ~1,000 chunks).
3. **Lexical search: BM25** over Postgres-normalised words (`to_tsvector` with the domain's
   text search configuration, `dutch` for the CAO). The heading path of a chunk counts twice.
4. **Query expansion** for the lexical search only, from the pack's `vocabulary.yaml`
   (groups of everyday words, CAO terms and abbreviations). The question's own words stay.
5. **Reciprocal Rank Fusion** (k=60) of the vector and lexical rankings.
6. **Optional cross-encoder reranker** (`reranker: cross_encoder`), off by default.

The evidence score that gates what the LLM sees stays the vector similarity (exact matches:
1.0), so `min_evidence_score` keeps its meaning whatever the ranking.

**Why BM25 and not Postgres `ts_rank`:** `ts_rank` has no inverse document frequency. In the
CAO, words such as *werknemer* occur in nearly every passage and drowned the rare, telling
words: lexical-only hit@1 on validation was 0.21 with `ts_rank` and 0.68 with BM25 (both with
the vocabulary). The BM25 index is an in-memory table per domain, built from Postgres'
lexemes in a few hundred milliseconds and rebuilt when the chunks change. No new tables or
migration.

## Measurements (2026-12-16/17, e5-base, k=8, Gemma 4 12B; runs in `data/evals/cao_ziekenhuizen/`)

Retrieval, validation split (31 cases):

| Configuration | hit@1 | hit@8 | MRR | nDCG@8 | p50 latency |
|---|---|---|---|---|---|
| vector only (Phase 3) | 0.714 | 0.857 | 0.753 | 0.749 | 123 ms |
| lexical (BM25), no vocabulary | 0.429 | 0.643 | 0.506 | 0.519 | 83 ms |
| lexical (BM25) + vocabulary | 0.679 | 0.786 | 0.699 | 0.687 | 83 ms |
| hybrid, no vocabulary | 0.607 | 0.821 | 0.688 | 0.697 | 132 ms |
| **hybrid + vocabulary (default)** | **0.714** | **0.893** | **0.766** | **0.769** | **131 ms** |
| + reranker mMiniLM-L12 (top 20) | 0.643 | 0.893 | 0.713 | 0.732 | 1.1 s |
| + reranker bge-reranker-v2-m3 (top 10) | 0.714 | 0.893 | 0.786 | 0.790 | 4.0 s |
| + reranker bge-reranker-v2-m3 (top 20) | 0.750 | 0.929 | 0.827 | 0.815 | 10.6 s |

Dev split (40 cases): vector 0.909 / 0.909 / 0.909 (hit@1 / hit@8 / MRR); hybrid + vocabulary
0.758 / **0.970** / 0.840; with bge reranker (top 10) 0.909 / 0.970 / 0.929.

Full answers (behaviour correct / fact recall by judge / unsupported-claim rate):

| | dev: vector | dev: hybrid | dev: hybrid + bge | val: vector | val: hybrid | val: hybrid + bge |
|---|---|---|---|---|---|---|
| behaviour | 0.975 | 1.000 | 1.000 | 0.839 | 0.839 | 0.839 |
| facts (judge) | 0.969 | 0.939 | 0.944 | 0.891 | 0.891 | 0.920 |
| unsupported | 0.052 | 0.096 | 0.061 | 0.074 | 0.087 | 0.122 |

## Consequences
- Hybrid + vocabulary is the default: it finds the right article in the top 8 more often on
  both splits (+6 and +4 points) for about 10 ms extra. It lowers hit@1 on dev, which matters
  little because the LLM reads all 8 passages.
- The answer-level differences are within the noise of 31 to 40 cases and one judge run; the
  retrieval gains are the reliable signal. A larger gold set (after review) will tell more.
- The bge reranker gives the best ranking but costs 4 to 10 s on CPU, because the GPU is
  full with the LLM. It stays available as configuration (`configs/experiments/`) and is
  worth turning on once it can run on a GPU.
- The vocabulary is domain content: it lives in the pack and is reviewed like the gold set
  (approved by Bouke on 2026-12-17). It was written partly while looking at validation failures, so the locked test
  split is the honest check before a release.
- Not done, because no measured failure needed it yet: a stored tsvector + GIN index (scale),
  an ANN (HNSW) index, cross-reference extraction, entity tables, LLM query rewriting and
  parent-section expansion.
