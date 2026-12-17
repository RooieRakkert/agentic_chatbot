# Phase 8 — Historical versions & second domain

**Goal:** prove the hard requirement for real. (1) Add the CAO Ziekenhuizen 2023–2025 as a separate version with date-correct answers. (2) Add a second, real knowledge domain end-to-end **without changing anything under `src/`**.
**Depends on:** Phase 5 (Phases 6 and 7 optional)
**Blueprint refs:** §2.3, §14.4, §24, Milestone 8

> **Extensibility checkpoint (final):** the second domain is added by a PR that only touches `domains/`, `docs/` and eval data. If core changes are needed, they are generic plugins merged in a *separate* PR first, and the reason is recorded in `docs/adding-a-domain.md`.

---

## Workstream A — Historical CAO versions  *(owns: `domains/cao_ziekenhuizen/`)*

- [ ] P8.A.1 Validate and add 2023–2025 source to the domain manifest as a separate version
- [ ] P8.A.2 Ingest; verify it never mixes with 2025–2027 results
- [ ] P8.A.3 Historical date resolution in `get_applicable_version` (should already work generically — verify)
- [ ] P8.A.4 Temporal eval cases ("Wat was de regel op 1 oktober 2024?")
- [ ] P8.A.5 Cross-version comparison workflow
- [ ] P8.A.6 Roll back one version's corpus release without affecting the other

## Workstream B — Second domain  *(owns: `domains/<new_id>/`)*

- [x] P8.B.1 Choose the domain — Bouke chose the Gedragscode Geneesmiddelenreclame (CGR, 1 July 2026) on 2026-12-17
- [x] P8.B.2 Write `domain.yaml`, vocabulary, prompts fragments, scope/disclaimer
- [x] P8.B.3 If a new parser type is needed (e.g. XML/HTML), add it as a generic plugin in a separate PR — no new parser; the PDF parser gained a generic margin-note layout, committed separately (ADR-017)
- [x] P8.B.4 Ingest, embed, small eval dataset (20+ cases), eval report — 49 cases; dev agent run 2026-12-17: behaviour 0.90, judged facts 0.87, unsupported claims 0.06
- [x] P8.B.5 Chat with it in the UI via the domain selector — both domains listed by the API and answering side by side; load test 16/16

## Workstream C — Documentation & retro  *(owns: `docs/`)*

- [x] P8.C.1 Finalise `docs/adding-a-domain.md` from what actually happened
- [x] P8.C.2 List every core change the second domain needed and why → [ADR-017](../docs/adr/017-second-domain.md)
- [ ] P8.C.3 Update README "known limitations"

---

## Acceptance criteria

- [ ] A date-specific question retrieves the version effective on that date
- [ ] Historical and current provisions are never silently mixed
- [ ] A document version can be ingested and rolled back independently
- [x] The second domain works end-to-end with zero domain-specific code in `src/`
- [ ] **Extensibility checkpoint** ticked
