# Phase 3 — Evaluation platform

**Goal:** one command evaluates a given configuration on a versioned gold dataset and writes a reproducible report. From here on, every retrieval/prompt/model change is measured.
**Depends on:** Phase 2 (runner needs the chat path), Phase 1 (dataset needs section IDs)
**Blueprint refs:** §13, Milestone 4

> **Extensibility checkpoint:** datasets live in each domain pack (`domains/<id>/evals/`); the runner and metrics are generic and run on `_fixture` in CI with a tiny dataset.

---

## Contract step

- [ ] P3.0.1 `EvalCase` schema (blueprint §13.2 JSON, generic: `domain_id`, `expected_section_ids`, `expected_answer_facts`, `expected_behavior`, `tags`)
- [ ] P3.0.2 `EvalRun` record: git commit, dataset version, corpus release, model/prompt/config versions, per-case + aggregate results
- [ ] P3.0.3 Migration: `evaluation_cases`, `evaluation_runs` (or JSON files under `evals/reports/` — pick the simpler, ADR)

## Workstream A — Gold dataset (human-heavy)  *(owns: `domains/cao_ziekenhuizen/evals/`)*

- [ ] P3.A.1 Grow seed set from P1.E to 100+ cases across all 12 categories
- [ ] P3.A.2 Expected sections, answer facts and behaviour (answer / clarify / abstain) per case
- [ ] P3.A.3 Review pass by you (domain-informed reviewer); record reviewer + rationale
- [ ] P3.A.4 Split into dev / validation / locked test, avoiding near-duplicate leakage across splits
- [ ] P3.A.5 Small adversarial/prompt-injection set
- [ ] P3.A.6 `_fixture` mini dataset (5–10 cases) for CI

## Workstream B — Retrieval metrics  *(owns: `evals/metrics/retrieval.py`)*

- [ ] P3.B.1 Precision@K, Recall@K, Hit Rate@K, MRR, MAP, nDCG@K (graded relevance) — pure functions + tests
- [ ] P3.B.2 Section recall and evidence coverage

## Workstream C — Answer & behaviour metrics  *(owns: `evals/metrics/answer.py`)*

- [ ] P3.C.1 Citation precision/recall, unsupported-claim rate (LLM-as-judge with versioned rubric in `evals/rubrics/`)
- [ ] P3.C.2 Answer correctness vs expected facts; completeness (conditions/exceptions)
- [ ] P3.C.3 Abstention accuracy and temporal correctness
- [ ] P3.C.4 Evaluate Ragas for faithfulness/relevance; adopt only where it beats our own simple metric in clarity

## Workstream D — Runner & reports  *(owns: `evals/runner.py`, `evals/reports/`)*

- [ ] P3.D.1 `kp eval --domain <id> --split dev --config <file>` runs cases through the real pipeline
- [ ] P3.D.2 Records full provenance (P3.0.2)
- [ ] P3.D.3 Machine-readable JSON + human-readable Markdown report with failing cases and their evidence
- [ ] P3.D.4 Compare two runs side by side
- [ ] P3.D.5 CI: run `_fixture` eval on every PR; CAO dev-split eval on demand

## Integration step

- [ ] P3.I.1 Baseline report for the Phase 2 system on the dev and validation splits (this is the number Phase 4 must beat)

---

## Acceptance criteria

- [ ] One command evaluates a specified configuration
- [ ] Every result records code, corpus, model, prompt and dataset versions
- [ ] A locked-test report can be reproduced
- [ ] Failed cases can be inspected with their retrieved evidence
- [ ] **Extensibility checkpoint** ticked
