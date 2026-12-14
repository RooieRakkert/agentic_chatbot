# Phase 0 — Foundations & contracts

**Goal:** a clean, runnable repository with the shared contracts, DB schema v1 and the domain-pack spec in place, so later phases can be built by parallel agents.
**Depends on:** nothing
**Blueprint refs:** §7, §9, §22 (steps 1–3), §25, Milestone 0

> **Extensibility checkpoint (R1–R5):** the domain-pack schema exists and validates both `domains/cao_ziekenhuizen/` and `domains/_fixture/`; the DB schema has `domain_id` and no CAO-shaped columns; the CI "no domain words in `src/`" check runs.

---

## Contract step (sequential — do first)

- [x] P0.0.1 Initialise git repo, `uv` project (`pyproject.toml`, `uv.lock`, `.python-version`), package `src/knowledge_platform/`
- [x] P0.0.2 Write ADR-011 *Domain packs and domain-agnostic core* (from PLAN §1)
- [x] P0.0.3 Define core contracts in `contracts/`: `DomainConfig`, `SourceSpec`, `DocumentVersion`, `Section`, `Chunk`, `Evidence`, `Citation`, `ChatRequest`, `ChatResponse` (Pydantic)
- [x] P0.0.4 Define Protocols in `contracts/`: `DocumentParser`, `StructureExtractor`, `Embedder`, `LLMClient`, `BlobStore` (only these for now — YAGNI)

## Workstream A — Tooling & CI  *(owns: repo root config, `.github/`, `Makefile`)*

- [x] P0.A.1 Ruff (lint + format), mypy/pyright, pytest config in `pyproject.toml`
- [x] P0.A.2 `Makefile` targets: `install`, `lint`, `typecheck`, `test`, `up`, `down`
- [x] P0.A.3 `.gitignore` (data/, PDFs, `.env`), `.env.example`
- [x] P0.A.4 GitHub Actions: lint + typecheck + unit tests on every PR
- [x] P0.A.5 CI guard: fail if `src/` contains forbidden domain words (`cao`, `artikel`, `nvz`, …; list in config)

## Workstream B — Database & local infra  *(owns: `db/`, `docker-compose.yml`)*

- [x] P0.B.1 `docker-compose.yml` with **Postgres + pgvector only** (pinned image, healthcheck, volume)
- [x] P0.B.2 SQLAlchemy models + Alembic setup (`db/migrations/`)
- [x] P0.B.3 Migration v1: `domains`, `documents`, `document_versions` (valid_from/valid_until, sha256 unique), `sections` (domain-defined `level` + `label`, parent, page range, raw/normalised text), `chunks`, `ingestion_runs`, `corpus_releases`
- [x] P0.B.4 Integration test fixture: disposable test database (pytest fixture)

## Workstream C — Domain packs & config  *(owns: `src/knowledge_platform/config/`, `src/knowledge_platform/domains/`, `domains/`)*

- [x] P0.C.1 Settings module (pydantic-settings, one source of truth for env config)
- [x] P0.C.2 `domain.yaml` JSON-schema/Pydantic model + loader + validation errors that are readable
- [x] P0.C.3 Plugin registry: register/resolve plugins by name
- [x] P0.C.4 `domains/cao_ziekenhuizen/domain.yaml` v1: identity, scope + out-of-scope list (AMS, CAO UMC, …), disclaimer, source manifest for 2025–2027 (URL, valid 2025-02-01 → 2027-01-31), hierarchy levels
- [x] P0.C.5 `domains/_fixture/`: tiny synthetic document (2–3 "chapters", a table) + `domain.yaml` with *different* hierarchy names than the CAO
- [x] P0.C.6 CLI entry point skeleton (`kp domains list`, `kp domains validate`)

## Workstream D — Documentation  *(owns: `README.md`, `docs/`)*

- [x] P0.D.1 README: purpose, quick start, `make` commands, link to PLAN and blueprint
- [x] P0.D.2 ADR-001 modular monolith, ADR-002 Postgres+pgvector, ADR-010 Compose boundary
- [x] P0.D.3 `docs/scope.md`: MVP scope, exclusions, source licensing/reuse notes, personas & sample journeys
- [x] P0.D.4 `docs/adding-a-domain.md` (first draft; refined in every phase)

## Integration step

- [ ] P0.I.1 `make up && make test` green on a clean clone — *green on a clean clone in the build container with a native Postgres 16 + pgvector; still to confirm with Docker Compose on Bouke's machine*
- [x] P0.I.2 `kp domains validate` passes for both domain packs

---

## Acceptance criteria

- [ ] A new developer can clone, run `make install up test`, and everything passes using only the README
- [x] Scope and source decisions are recorded (`docs/scope.md`, `domains/cao_ziekenhuizen/domain.yaml`)
- [x] No secrets or PDFs are committed (`.gitignore`: `.env`, `*.pdf`, `data/`)
- [x] **Extensibility checkpoint** ticked (see top)

---

## Notes from the build (2026-12-14)

- **Deviations:** tooling uses mypy (strict, `src/` only). The R1 guard is a pytest test
  (`tests/unit/test_core_is_domain_agnostic.py`), so it runs locally and in CI; word list in
  `pyproject.toml`. Added `Document` and `SectionRef` contracts; `SourceSpec` got `document`
  (groups versions) and optional `path` (file shipped in the pack, used by `_fixture`).
  Chunks carry `domain_id` + `document_version_id` (denormalised for retrieval filters).
  Migration v1 also enables the `vector` extension and adds `corpus_release_versions`.
- **For Phase 1:** pin the exact NVZ PDF URL + SHA-256 in `domains/cao_ziekenhuizen/`;
  CAO heading patterns are a first guess to tune on the real PDF; register parsers named
  `pdf` (CAO) and `text` (`_fixture`), and make `kp domains validate` check plugin names.
