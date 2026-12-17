# ADR-019: Structured data, calculators and guarded Text2SQL

**Status:** Accepted (2026-12-18)

## Context
Blueprint §12 and Phase 7: numeric and table questions ("what do I earn at ip-nr 50 and 32
hours?") should be answered from validated values with deterministic code, not by a model doing
arithmetic over a 100-row table. Text2SQL is allowed only "tightly guarded and read-only".
Rule R1 still holds: no domain logic in `src/`.

## Decision
- **Datasets are files in the domain pack**, `domains/<id>/structured/<dataset>.yaml`: values
  with a key, a validity period, the source section path and a cell reference (page, table,
  row, column). `kp structured extract` fills the rows from ingested table sections and checks
  every key/value pair against the original PDF page text, read separately from the table
  parser. The file is then a `draft`; a reviewer sets `review_status: approved` and
  `reviewed_by` (the contract refuses `approved` without it). `kp structured load` writes the
  rows to `structured_provisions`, with the review status per row. Files keep the review in Git,
  next to the gold sets; the table holds what the agent may use.
- **Only approved rows are used**, by calculators (query filter) and by SQL (a view).
- **Calculators are configuration, not plugins with code.** A domain declares them in
  `domain.yaml`: typed inputs with limits, parameters read from datasets (a fixed key or a key
  from an input), an arithmetic formula, the unit, rounding and stated assumptions. The core
  parses the formula with `ast` (numbers, names, + - * /, min, max; never `eval`) and computes
  with `Decimal`. Every parameter carries its source section, so the answer can cite it. This
  replaces the "plugin registry" of the plan: a formula over sourced values covers salary,
  allowance and fee questions without domain code; a real plugin can be added when a rule
  needs logic a formula cannot express.
- **Text2SQL, three layers.** (1) sqlglot validation: one statement, a plain SELECT on the
  view `approved_provisions` only, its columns only, allowlisted functions only, no CTEs,
  locks, `SELECT INTO`, parameters or schema-qualified names; a LIMIT of at most 50 is forced.
  (2) Execution in a `READ ONLY` transaction as role `kp_readonly`, which may read the view and
  nothing else; the view shows the approved rows of the domain set with `SET LOCAL
  kp.domain_id` (the validator forbids `set_config` and `current_setting`). (3) A 2 s
  statement timeout, a row cap and a cell size cap. Database errors become "the query could not
  be run". The SQL allowlist per domain is the domain's own approved datasets plus the
  `query_approved_data` tool being enabled in its `domain.yaml`.
- **Agent route.** A new intent `calculation`. One model call plans `calculate` (calculator and
  inputs), `ask` (a missing input: the answer is a clarification question), `query` (SQL) or
  `none`. The tool result becomes evidence E1, pinned (shown as is, not widened to a parent),
  followed by the source sections; the usual generation, citation check and number check apply.
  Any failed or refused plan falls back to a normal document search, so a calculation route can
  only add answers, not remove them.

## Consequences
- A domain with tables gains exact answers by adding YAML: datasets, calculators, eval cases.
- Values are only as good as the review. Until a reviewer approves a dataset, its questions
  are answered from the documents as before.
- `kp_readonly` is a cluster-wide role; the migration creates it if missing and never drops it.
