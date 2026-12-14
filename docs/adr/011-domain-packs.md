# ADR-011: Domain packs and a domain-agnostic core

**Status:** Accepted (Phase 0)

## Context
The first domain is the Dutch hospital CAO, but adding new knowledge domains quickly is a hard
requirement. If domain terms leak into code (columns named after articles, `if domain == …`
branches, hard-coded prompts) every new domain becomes a rewrite.

## Decision
1. **R1 – Core is domain-agnostic.** `src/` speaks of domains, documents, versions, sections,
   chunks and evidence. A test fails if `src/` contains a forbidden domain word (list in
   `pyproject.toml`).
2. **R2 – A domain is a folder.** `domains/<id>/domain.yaml` holds identity, scope,
   disclaimer, source manifest, hierarchy levels with heading patterns, and plugin choices.
   It is validated against `contracts.DomainConfig` (`kp domains validate`).
3. **R3 – Generic data model.** Tables carry a `domain_id` (directly or via their parent).
   Sections have a free-text `level` (from the domain's hierarchy) and `label`; no
   domain-shaped columns.
4. **R4 – Extend by plugin.** New behaviour is a generic plugin registered by name
   (`domains.plugins.Registry`) and switched on in `domain.yaml`. Branching on a domain id in
   core code is a review blocker.
5. **R5 – Proven continuously.** `domains/_fixture/` is a small synthetic domain with
   deliberately different structure (other language, level names and label formats). From
   Phase 1 every pipeline runs on it in the tests.

## Consequences
- Adding a domain = create a folder, write `domain.yaml`, ingest, add evals. Zero changes in
  `src/` is the acceptance test (Phase 8).
- Some indirection: hierarchy and patterns live in YAML instead of code.
- When a domain truly needs new behaviour, we first build the generic plugin, then configure it.
