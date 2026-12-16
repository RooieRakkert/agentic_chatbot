# ADR-015: Evaluation datasets and results as files, not database tables

**Status:** Accepted (Phase 3)

## Context
Phase 3 needs versioned gold datasets and a record of every evaluation run with its full
provenance (blueprint §13.4). The tracker offered two options: `evaluation_cases` /
`evaluation_runs` tables, or files.

## Decision
- **Datasets** are JSONL files in the domain pack (`domains/<id>/evals/<split>.jsonl`), one
  `EvalCase` per line. They are reviewed in pull requests like code; a run records the
  file's sha256 as the dataset version.
- **Runs** are written by `kp eval` to `data/evals/<domain>/<run_id>.json` (the full
  `EvalRun`: git commit, dataset hash, corpus sha256 + parser version + embedded chunk counts,
  retrieval/LLM/prompt/judge settings, environment, per-case and aggregate results) plus a
  Markdown report with the failed cases and their retrieved evidence.
  `kp eval-compare a.json b.json` puts two runs side by side.
- No new tables, no experiment-tracking service (MLflow etc.): YAGNI until runs need to be
  shared between machines or queried across many runs.

## Consequences
- Reproducing a run = check out its commit, ingest the same source (sha256 pinned in
  `domain.yaml`), and run `kp eval` with the same settings (`--config`).
- Run files stay local (`data/` is not committed). Baseline numbers that matter are copied
  into the phase tracker.
- Metrics are our own small pure functions (`evaluation/metrics.py`) plus an LLM judge with a
  versioned rubric. Ragas was not adopted: it needs an LLM for every metric and adds a heavy
  dependency, while our lexical metrics are transparent and the judge covers paraphrases.
