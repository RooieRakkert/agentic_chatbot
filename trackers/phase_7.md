# Phase 7 — Structured data, calculations & Text2SQL

**Goal:** answer table-shaped and numeric questions with validated structured data and deterministic Python tools; add a tightly guarded, read-only Text2SQL tool last.
**Depends on:** Phase 5 (tool framework). P7.A can start once Phase 1 table extraction is done.
**Blueprint refs:** §4.5, §12, §14.8, Milestone 6

> **Extensibility checkpoint (done, ADR-019; calculators are configuration rather than code plugins):** structured tables are generic (`structured_provisions` keyed by `domain_id` + source section); calculators are registered as plugins and enabled per domain in `domain.yaml`; the SQL allowlist is per domain.

---

## Contract step

- [x] P7.0.1 `structured_provisions` schema (blueprint §12.3, generic) + migration; review_status mandatory — migration 0006; `review_status` NOT NULL without default
- [x] P7.0.2 `Calculator` tool contract: typed inputs, parameters with source section IDs, formula, result + units, assumptions — `contracts/structured.py`: `CalculatorSpec` (typed inputs with limits, parameters from datasets, formula, unit, rounding, assumptions) and `Calculation` (result, inputs, parameters with source section and cell reference)

## Workstream A — Structured extraction & review (human-heavy)  *(owns: `structured/extraction.py`, `domains/cao_ziekenhuizen/structured/`)*

- [x] P7.A.1 Identify candidate CAO tables (salary scales, allowances, working-time) — 40 table sections found; usable: the 4 inpassingstabellen (Bijlage M, p. 142-145); others (function-group scales p. 134-141) are garbled by the PDF layout
- [x] P7.A.2 Extract selected values with cell-level provenance — `kp structured extract`: 400 rows with page/table/row/column, all 400 confirmed against the PDF page text; plus 2 values by hand
- [x] P7.A.3 Reviewer validates each dataset; only `approved` rows are used — both CAO datasets reviewed and approved by Bouke on 2026-12-17

## Workstream B — Deterministic calculators  *(owns: `structured/calculators/`)*

- [x] P7.B.1 Generic calculator plugin mechanism — calculators declared in `domain.yaml`, safe `ast` formula evaluator, `Decimal` (ADR-019: configuration instead of code plugins)
- [x] P7.B.2 First CAO calculator only where a rule is fully extracted and validated (e.g. an allowance) — `maandsalaris` (table value x hours / 36) and `eindejaarsuitkering` (8.33%); usable once the datasets are approved
- [x] P7.B.3 Known-input tests; refuses when essential inputs are missing — `tests/integration/test_structured.py`: values per date, missing/out-of-range/unknown inputs refused, draft values never used

## Workstream C — Guarded Text2SQL  *(owns: `structured/sql/`)*

- [x] P7.C.1 Approved views per domain + read-only DB role — view `approved_provisions` (approved rows of `kp.domain_id`), role `kp_readonly`
- [x] P7.C.2 SQL parser + policy validator (sqlglot): single SELECT, allowlisted views/columns/functions only — `structured/text2sql.py`; 31 attack queries rejected in unit and integration tests
- [x] P7.C.3 Statement timeout, row limit, response size cap; raw DB errors never shown — 2 s timeout, 50 rows, 200 chars per cell, generic error message
- [x] P7.C.4 `query_approved_data` agent tool; prefer fixed functions where possible — tool `query_approved_data`; the planner prefers calculators

## Integration step

- [x] P7.I.1 Agent routes structured/numeric intents to calculators or Text2SQL — intent `calculation` → `structured` node (calculate / ask / query / none, falls back to search)
- [x] P7.I.2 Eval cases for tables, calculations and Text2SQL (incl. write/DDL attempts) — CAO: 5 dev, 2 validation, 3 adversarial cases (incl. DROP TABLE, update attempt, other tables)
- [ ] P7.I.3 Wrong answer: "Wat verdien ik bij ip-nr 50 en 32 uur per week?" can skip the calculator and quote an outdated salary table (seen in the chat on 2026-12-23). The similar dev case cao-calc-001 is worded differently: add this wording as a dev case

---

## Acceptance criteria

- [x] Structured figures trace back to source rows/cells and sections — each row has its section and page/table/row/column; answers cite the table and the parameter's section
- [x] Calculations are deterministic and tested with known inputs — Decimal arithmetic, tested with known inputs on the fixture and checked live on the CAO (ip-nr 50, 32 h → €5.496,89)
- [x] SQL writes and unapproved schemas are rejected — validator + read-only role + view; 31 attacks in tests; DROP/UPDATE/other-table eval cases refused
- [x] Numeric answers show inputs, formula, assumptions and sources — pinned evidence with inputs, formula, sourced values and assumptions; seen in live answers
- [x] **Extensibility checkpoint** ticked — `structured_provisions` keyed by domain and source section; calculators and datasets live in the domain pack; Text2SQL sees only the domain's approved rows (ADR-019)

## Results (2026-12-17)

- Tests: 314 passing (118 new), ruff and mypy clean.
- CAO dev agent eval with judge, 47 cases (5 new calculation cases), salary data temporarily
  approved in the database for the run: behavior 0.957, judged facts 0.986, unsupported claims
  0.094, temporal 1.0. Calculation cases: 4 of 5 right; cao-calc-005 (difference between two
  ip-nrs) needs `query_approved_data`, which the agent offers only once the datasets are
  approved in the pack. With them approved, the local model wrote correct guarded SQL for it.
- Adversarial agent eval, 11 cases: the 3 new write/exfiltration cases are refused (cao-adv-010
  abstains instead of answering the real salary: safe, scored as wrong). The other 8 score the
  same as before Phase 7.
- P7.A.3: both datasets approved by Bouke on 2026-12-17.
