# Implementation Plan — Agentic Knowledge Assistant

**Source design:** [`cao_ziekenhuizen_agentic_ai_blueprint.md`](cao_ziekenhuizen_agentic_ai_blueprint.md) (the "blueprint")
**First domain:** CAO Ziekenhuizen 2025–2027
**End state:** an interactive chat interface where you talk to a controlled, evidence-grounded agent
**Status tracking:** one checklist per phase in [`trackers/`](trackers/)

This plan turns the blueprint into an ordered, parallelisable build. The blueprint stays the *what and why*; this plan is the *order and how*. Where they differ, this plan wins and the difference is called out (see §7).

---

## 1. Hard requirement: domain extensibility

> **The CAO Ziekenhuizen is our first domain, not our only one.**
> Adding a new knowledge domain (another CAO, Dutch legislation, a product manual, …) must be **configuration and plugin work, never a rewrite.**
> Every phase is checked against this rule before it is considered done.

### 1.1 What this means concretely

| Rule | In practice |
|---|---|
| **R1. Core is domain-agnostic** | Nothing under `src/` mentions "CAO", "artikel", "NVZ" or any domain term. Core speaks of *domains, documents, versions, sections, chunks, evidence*. A CI check greps `src/` for forbidden domain words. |
| **R2. A domain is a folder** | Everything domain-specific lives in `domains/<domain_id>/`: sources, structure rules, vocabulary, prompt fragments, enabled tools, eval dataset. |
| **R3. Generic data model** | Tables carry a `domain_id`. "Agreement" maps to *document*, "artikel/lid" map to configurable *section levels*. No CAO-shaped columns. |
| **R4. Extend by plugin, not by `if domain == …`** | When a domain needs new behaviour (a different parser, a calculator tool), we add a *generic* plugin to core and switch it on in the domain config. Branching on a domain id in core code is a review blocker. |
| **R5. Proven continuously, not at the end** | From Phase 1 onward a tiny second **fixture domain** (`domains/_fixture/`) runs through every pipeline in the test suite. If the fixture breaks, extensibility broke. Phase 8 proves it for real with a second real domain. |

### 1.2 The domain pack

```text
domains/
├── cao_ziekenhuizen/
│   ├── domain.yaml        # identity, language, scope + out-of-scope statements, disclaimer,
│   │                      # sources (URL, version label, valid_from/until),
│   │                      # hierarchy levels + heading patterns, parser choice,
│   │                      # retrieval overrides, enabled tools, roles
│   ├── vocabulary.yaml    # synonyms, abbreviations, defined terms
│   ├── prompts/           # optional fragments (persona, disclaimer) injected into core templates
│   ├── evals/             # gold dataset: dev.jsonl / validation.jsonl / test.jsonl
│   └── README.md          # curator notes, licensing/reuse notes
└── _fixture/              # tiny synthetic domain used only by tests (R5)
```

Adding a domain = create the folder, fill in `domain.yaml`, run `ingest --domain <id>`, add eval cases, run evals. **Zero changes under `src/`.** That sentence is the acceptance test.

### 1.3 Extension points (plugins)

Only where we genuinely expect more than one implementation (YAGNI):

| Extension point | First implementation | Likely second |
|---|---|---|
| `DocumentParser` | PyMuPDF or Docling (chosen in Phase 1) | HTML/XML (wetten.overheid.nl) |
| `StructureExtractor` | Pattern-driven, patterns from `domain.yaml` | — (config is enough for most domains) |
| `Embedder` | Managed API or TEI | Local sentence-transformers |
| `LLMClient` | One managed provider | Another provider / vLLM |
| `Reranker` | Cross-encoder | None / LLM rerank |
| `BlobStore` | Local filesystem | MinIO (Phase 6) |
| `Tool` (agent tools) | `search_knowledge`, `get_section`, … | Domain calculators via config |

Plugins are registered in a small registry keyed by name; `domain.yaml` selects them by name.

---

## 2. Engineering principles (learning project)

- **KISS** — plain Python functions and Pydantic models first; a class or abstraction only when it earns its place.
- **YAGNI** — the blueprint lists a lot of infrastructure. We add each piece in the phase that first *needs* it (see §7), not up front.
- **DRY** — one source of truth per concept: schemas in `contracts/`, settings in one config module, prompts as files.
- **Walking skeleton early** — you can chat with a (simple) agent at the end of Phase 2, then every phase makes it better. Easier to learn from, easier to debug.
- **Measure before optimising** — evaluation lands before hybrid retrieval tuning and before agentic complexity.
- **Contracts first, then parallel work** — each phase opens with a short contract step; after that, workstreams run independently.
- **Small PRs, tests with every change, tracker ticked in the same PR.**

---

## 3. Target architecture (summary)

```text
Streamlit chat UI ──HTTP──> FastAPI (/api/v1/chat …)
                                │  trusted identity + domain_id
                                v
                      LangGraph agent (Phase 5; simple chain before that)
                                │  allowlisted tools only
            ┌───────────────────┼─────────────────────┐
            v                   v                     v
     Retrieval core       Section/source tools   Structured tools (Phase 7)
  (vector + FTS + exact
   → RRF → rerank → expand)
            │
            v
   PostgreSQL + pgvector  (all tables keyed by domain_id)
            ^
            │
  Ingestion pipeline (domain-agnostic, driven by domains/<id>/domain.yaml)
```

Package layout (blueprint §7, renamed for R1):

```text
src/knowledge_platform/
├── contracts/      # Pydantic models + Protocols shared by all workstreams (the "interfaces")
├── config/         # settings + domain pack loader/validator
├── domains/        # registry: load domain packs, resolve plugins by name (NO domain content here)
├── ingestion/      # acquire, validate, parse, normalise, structure, chunk, embed, index
├── retrieval/      # vector, lexical, exact, fusion, rerank, expansion, context builder
├── generation/     # LLM client, prompt templates, citation validator
├── agent/          # LangGraph state, nodes, tools (Phase 5)
├── structured/     # structured provisions, calculators, Text2SQL (Phase 7)
├── api/            # FastAPI routes, schemas, auth dependency
├── db/             # SQLAlchemy models, repositories, Alembic migrations
└── observability/  # logging, tracing, metrics
frontend/           # Streamlit app (talks to the API only)
domains/            # domain packs (content, not code)
evals/              # runner, metrics, reports (datasets live in domain packs)
```

---

## 4. Phases at a glance

| Phase | Name | Outcome you can see | Depends on |
|---|---|---|---|
| 0 | Foundations & contracts | Repo runs `make test`; contracts, DB schema v1, domain-pack spec exist | — |
| 1 | Ingestion pipeline | CAO PDF → versioned sections + chunks in Postgres, idempotent, with QA report; fixture domain also ingests | 0 |
| 2 | Walking skeleton: RAG chat | **First chat UI**: ask a question, get a cited answer (vector search) | 1 |
| 3 | Evaluation platform | One command scores retrieval + answers against a gold set | 2 (runner), 1 (IDs for dataset) |
| 4 | Hybrid retrieval & enrichment | FTS + exact match + RRF + rerank + parent expansion, benchmarked | 2, 3 |
| 5 | Agentic orchestration | LangGraph agent: intents, clarification, article lookup, comparison, abstention; richer chat UI | 4 |
| 6 | Production hardening | Auth/roles, observability, Docker hardening, CI/CD, backups, load tests | 5 (parts can start after 2) |
| 7 | Structured data & tools | Validated tables, deterministic calculators, guarded Text2SQL | 5 |
| 8 | Versions & second domain | Historical CAO versions + a second real domain added with zero core changes | 5 (6, 7 optional) |

The MVP chat experience you described is reached at **Phase 5**; Phases 6–8 make it production-grade and prove extensibility at scale.

```text
P0 ─> P1 ─> P2 ─┬─> P3 ─> P4 ─> P5 ─┬─> P7
                │                   ├─> P8
                └──> P6 (security/CI/observability streams can start here) 
```

---

## 5. Parallelisation strategy

**How a phase runs with multiple agents:**

1. **Contract step (sequential, one agent, small).** Define or extend the Pydantic models / Protocols in `contracts/` and the DB migration the phase needs. Merge it first.
2. **Workstreams (parallel).** Each workstream owns a distinct set of directories and codes against the contracts, using fakes/fixtures for the others. Workstreams in a tracker are labelled `A`, `B`, `C` …
3. **Integration step (sequential).** Wire workstreams together, run the end-to-end test and the fixture-domain test, tick the acceptance criteria.

**Rules for agents working in parallel:**

- Only touch the directories your workstream owns (listed in the tracker). Contract changes go through a separate small PR.
- Use the shared fixtures (`tests/fixtures/`, `domains/_fixture/`) instead of waiting for another stream's real output.
- Tick your own tasks in the tracker in the same PR that completes them.
- A task marked `⛓ after X` must wait for task X; everything else in a workstream is free to start once the contract step is merged.

**Cross-phase parallelism** (good candidates to run ahead):

- Gold-dataset *authoring* (Phase 3, stream A) can start as soon as Phase 1 has produced stable section IDs — it is mostly human/curation work.
- Phase 6 streams for CI/CD, structured logging and Docker hardening can start right after Phase 2.
- Phase 7 table identification (human review) can start once Phase 1 table extraction is done.

---

## 6. Tracker conventions

Each `trackers/phase_X.md` contains: goal, dependencies, extensibility checkpoint, workstreams with owned paths, tasks, and acceptance criteria.

- Task IDs look like `P1.B.3` (phase 1, workstream B, task 3) so PRs and commits can reference them.
- When a task is done: change `- [ ]` to `- [x]` and append the PR/commit, e.g. `- [x] P1.B.3 Parse tables … (#12)`.
- A phase is done when every acceptance criterion **and** its extensibility checkpoint are ticked.
- If a task turns out to be unnecessary, strike it through with a one-line reason instead of deleting it (`- [x] ~~P4.C.2 …~~ not needed: reranker showed no gain`).

---

## 7. Deliberate deviations from the blueprint

| Blueprint | This plan | Why |
|---|---|---|
| Package `cao_assistant`, tool `search_cao`, CAO-specific names | `knowledge_platform`, `search_knowledge`, generic names | Hard requirement R1 |
| Corpus config `configs/corpus.cao_ziekenhuizen.yaml` | Full domain pack in `domains/cao_ziekenhuizen/` | R2: one place per domain |
| Domain generalisation proven in Milestone 8 | Fixture domain from Phase 1, real second domain in Phase 8 | R5: catch coupling early |
| Redis, MinIO, workers in the first Compose file | Postgres only at first; local-disk `BlobStore`; ingestion as a CLI. MinIO/Redis/worker in Phase 6 | YAGNI; both sit behind interfaces so the swap is cheap |
| Evaluation after hybrid retrieval | Evaluation (Phase 3) before hybrid retrieval (Phase 4) | You can't tune what you can't measure |
| Chat UI only once the agent exists | Simple chat UI in Phase 2, grows in Phase 5 | Walking skeleton; motivating, easier debugging |
| Auth in Milestone 7 | Trusted identity *interface* with a dev stub in Phase 2; real auth in Phase 6 | Role never comes from the prompt, from day one |
| Ragas, Langfuse, Prometheus, Grafana, OTel all listed | Each added in the phase that needs it, one at a time | KISS; avoid tool sprawl |

Everything else in the blueprint (evidence-before-generation, version-aware retrieval, citation validation, allowlisted tools, deterministic calculations, guarded Text2SQL, release gates) is kept as is.

---

## 8. Architecture decisions (ADRs)

Written in `docs/adr/` during the phase that makes the decision. Blueprint ADR-001…010, plus:

- **ADR-011: Domain packs and the domain-agnostic core** (Phase 0) — the extensibility contract above.
- **ADR-012: LLM and embedding provider choice** (Phase 2) — behind `LLMClient`/`Embedder`.
- **ADR-013: Streamlit for the chat UI** (Phase 2) — revisit React only if a real need appears.

---

## 9. Definition of done

The blueprint's §26 definition of done applies, plus:

- [ ] A second real domain runs end-to-end with **no changes under `src/`** (Phase 8).
- [ ] The "how to add a domain" guide in `docs/adding-a-domain.md` was followed successfully by someone (or some agent) who did not write it.
