# Phase 7 — Structured data, calculations & Text2SQL

**Goal:** answer table-shaped and numeric questions with validated structured data and deterministic Python tools; add a tightly guarded, read-only Text2SQL tool last.
**Depends on:** Phase 5 (tool framework). P7.A can start once Phase 1 table extraction is done.
**Blueprint refs:** §4.5, §12, §14.8, Milestone 6

> **Extensibility checkpoint:** structured tables are generic (`structured_provisions` keyed by `domain_id` + source section); calculators are registered as plugins and enabled per domain in `domain.yaml`; the SQL allowlist is per domain.

---

## Contract step

- [ ] P7.0.1 `structured_provisions` schema (blueprint §12.3, generic) + migration; review_status mandatory
- [ ] P7.0.2 `Calculator` tool contract: typed inputs, parameters with source section IDs, formula, result + units, assumptions

## Workstream A — Structured extraction & review (human-heavy)  *(owns: `structured/extraction.py`, `domains/cao_ziekenhuizen/structured/`)*

- [ ] P7.A.1 Identify candidate CAO tables (salary scales, allowances, working-time)
- [ ] P7.A.2 Extract selected values with cell-level provenance
- [ ] P7.A.3 Reviewer validates each dataset; only `approved` rows are used

## Workstream B — Deterministic calculators  *(owns: `structured/calculators/`)*

- [ ] P7.B.1 Generic calculator plugin mechanism
- [ ] P7.B.2 First CAO calculator only where a rule is fully extracted and validated (e.g. an allowance)
- [ ] P7.B.3 Known-input tests; refuses when essential inputs are missing

## Workstream C — Guarded Text2SQL  *(owns: `structured/sql/`)*

- [ ] P7.C.1 Approved views per domain + read-only DB role
- [ ] P7.C.2 SQL parser + policy validator (sqlglot): single SELECT, allowlisted views/columns/functions only
- [ ] P7.C.3 Statement timeout, row limit, response size cap; raw DB errors never shown
- [ ] P7.C.4 `query_approved_data` agent tool; prefer fixed functions where possible

## Integration step

- [ ] P7.I.1 Agent routes structured/numeric intents to calculators or Text2SQL
- [ ] P7.I.2 Eval cases for tables, calculations and Text2SQL (incl. write/DDL attempts)

---

## Acceptance criteria

- [ ] Structured figures trace back to source rows/cells and sections
- [ ] Calculations are deterministic and tested with known inputs
- [ ] SQL writes and unapproved schemas are rejected
- [ ] Numeric answers show inputs, formula, assumptions and sources
- [ ] **Extensibility checkpoint** ticked
