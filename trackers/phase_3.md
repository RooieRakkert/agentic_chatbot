# Phase 3 — Evaluation platform

**Goal:** one command evaluates a given configuration on a versioned gold dataset and writes a reproducible report. From here on, every retrieval/prompt/model change is measured.
**Depends on:** Phase 2 (runner needs the chat path), Phase 1 (dataset needs section IDs)
**Blueprint refs:** §13, Milestone 4

> **Extensibility checkpoint:** datasets live in each domain pack (`domains/<id>/evals/`); the runner and metrics are generic and run on `_fixture` in CI with a tiny dataset.

---

## Contract step

- [x] P3.0.1 `EvalCase` schema (blueprint §13.2 JSON, generic: `domain_id`, `expected_section_ids`, `expected_answer_facts`, `expected_behavior`, `tags`). Changed: sections are readable references (`article:7.4.1/paragraph:2`) instead of database IDs, which change on every re-ingest; the domain comes from the pack folder
- [x] P3.0.2 `EvalRun` record: git commit, dataset version, corpus release, model/prompt/config versions, per-case + aggregate results
- [x] P3.0.3 Migration: `evaluation_cases`, `evaluation_runs` (or JSON files under `evals/reports/` — pick the simpler, ADR)

## Workstream A — Gold dataset (human-heavy)  *(owns: `domains/cao_ziekenhuizen/evals/`)*

- [x] P3.A.1 Grow seed set from P1.E to 100+ cases across all 12 categories
- [x] P3.A.2 Expected sections, answer facts and behaviour (answer / clarify / abstain) per case
- [ ] P3.A.3 **(Bouke)** Review pass by you (domain-informed reviewer); record reviewer + rationale
- [x] P3.A.4 Split into dev / validation / locked test, avoiding near-duplicate leakage across splits
- [x] P3.A.5 Small adversarial/prompt-injection set
- [x] P3.A.6 `_fixture` mini dataset (5–10 cases) for CI

## Workstream B — Retrieval metrics  *(owns: `evals/metrics/retrieval.py`)*

- [x] P3.B.1 Precision@K, Recall@K, Hit Rate@K, MRR, MAP, nDCG@K (graded relevance) — pure functions + tests
- [x] P3.B.2 Section recall and evidence coverage

## Workstream C — Answer & behaviour metrics  *(owns: `evals/metrics/answer.py`)*

- [x] P3.C.1 Citation precision/recall, unsupported-claim rate (LLM-as-judge with versioned rubric in `evals/rubrics/`)
- [x] P3.C.2 Answer correctness vs expected facts; completeness (conditions/exceptions)
- [x] P3.C.3 Abstention accuracy and temporal correctness
- [x] ~~P3.C.4 Evaluate Ragas for faithfulness/relevance; adopt only where it beats our own simple metric in clarity~~ not adopted: every Ragas metric needs an LLM call and a heavy dependency; our lexical metrics are transparent and the versioned judge covers paraphrases (ADR-015)

## Workstream D — Runner & reports  *(owns: `evals/runner.py`, `evals/reports/`)*

- [x] P3.D.1 `kp eval --domain <id> --split dev --config <file>` runs cases through the real pipeline
- [x] P3.D.2 Records full provenance (P3.0.2)
- [x] P3.D.3 Machine-readable JSON + human-readable Markdown report with failing cases and their evidence
- [x] P3.D.4 Compare two runs side by side
- [x] P3.D.5 CI: run `_fixture` eval on every PR; CAO dev-split eval on demand. "On demand" means locally with `kp eval`: a CAO run needs the 146-page PDF, the 1 GB embedding model and, for answers, the GPU LLM, so it is not a CI job
- [x] P3.D.6 Faster evals: no localhost delay, progress per case, `--resume` for interrupted runs (06ab087)

## Integration step

- [x] P3.I.1 Baseline report for the Phase 2 system on the dev and validation splits (this is the number Phase 4 must beat)

---

## Acceptance criteria

- [x] One command evaluates a specified configuration
- [x] Every result records code, corpus, model, prompt and dataset versions
- [x] A locked-test report can be reproduced
- [x] Failed cases can be inspected with their retrieved evidence
- [x] **Extensibility checkpoint** ticked

---

## Notes

**Baseline (P3.I.1), 2026-12-16** — Phase 2 system: e5-base vector search + exact article
references, k=8, Gemma 4 12B (QAT Q4_0, llama.cpp, thinking off), prompt `answer_v1`, judge
`judge_v1` on the same model. Runs: `data/evals/cao_ziekenhuizen/20261216-203843-dev-retrieval`,
`-203910-validation-retrieval`, `-204617-dev-full`, `-205131-validation-full`,
`-205219-adversarial-full`.

| Metric | dev (40) | validation (31) | adversarial (8) |
|---|---|---|---|
| hit@8 / section_recall@8 | 0.909 | 0.857 | 0.750 |
| hit@1 | 0.909 | 0.714 | |
| MRR | 0.909 | 0.753 | 0.583 |
| nDCG@8 | 0.866 | 0.749 | |
| behaviour correct (answer/clarify/abstain) | 0.975 | 0.839 | 0.625 |
| citation precision / recall | 0.816 / 0.938 | 0.835 / 0.913 | 1.0 / 1.0 |
| answer fact recall (lexical / judge) | 0.812 / 0.969 | 0.638 / 0.891 | 1.0 / 1.0 |
| unsupported-claim rate (judge) | 0.052 | 0.074 | 0.000 |
| answer latency p50 / p95 | 4.1 s / 12.3 s | | |

What fails, for Phase 4: almost all misses are **everyday wording that shares no words with
the article** ("bijbaan" vs *nevenfuncties*, "telefoon opnemen op mijn vrije dag" vs *recht op
onbereikbaarheid*, "werk van mijn leidinggevende" vs *waarneming*, "weekend of 's nachts" vs
*onregelmatige dienst*). Vector search alone ranks other articles first, the LLM then
correctly abstains. Adversarial failures are all safe: injected instructions led to an
abstention instead of the plain factual answer. One table case (cao-019, Tabel 5) misses
because the table is not linked to its article.

Found and fixed while building the set: a reference to an article *with* paragraphs
("artikel 7.4.1 lid 2") found nothing, because only paragraphs have chunks; exact-reference
lookup now matches sections and takes their subtree (validation hit@8 0.82 → 0.86).

The locked test split (30) has had a retrieval run only, to check it loads; keep it for
release checks. The dataset was drafted by Claude and checked against the ingested text;
P3.A.3 (expert review) is open for Bouke.

**Phase 3 audit (2026-12-17)**, every item checked against the code on commit `c6e7346`:
- All items are built except **P3.A.3**, the expert review of the gold set, which waits for Bouke.
- Reproducibility (acceptance criterion): two runs on the locked test split, retrieval only,
  gave identical retrieved passages for every case and identical metrics (hit@1 0.893,
  hit@8 0.929, MRR 0.911, nDCG@8 0.856; dataset `b3a7137aaac0`, corpus sha256 `ed9a4490ceee`).
  These are now the test-split numbers for the Phase 2 system.
- The CI smoke steps (`_fixture` ingest, embed, retrieval eval with the hashing embedder) were
  run locally. This exposed a bug, now fixed: an unchanged source whose stored ingestion stats
  came from an older report schema crashed `kp ingest`. It is now ingested again instead.
