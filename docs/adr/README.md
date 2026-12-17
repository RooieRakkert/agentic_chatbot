# Architecture Decision Records

One file per decision: context, decision, consequences. Numbers follow the blueprint
(ADR-001…010) plus the plan's additions (ADR-011+). Write an ADR in the phase that makes the
decision; supersede rather than rewrite an accepted ADR.

| ADR | Title | Status |
|---|---|---|
| [001](001-modular-monolith.md) | Modular monolith | Accepted |
| [002](002-postgres-pgvector.md) | PostgreSQL + pgvector as the single store | Accepted |
| [003](003-chunking.md) | Structural chunking; search small, show the whole section | Accepted |
| [004](004-hybrid-retrieval.md) | Hybrid retrieval: vector + BM25, RRF, domain vocabulary | Accepted |
| [005](005-agent-orchestration.md) | Agent: a fixed LangGraph workflow, model only for understanding and writing | Accepted |
| [010](010-compose-boundary.md) | Docker Compose and its limits | Accepted |
| [011](011-domain-packs.md) | Domain packs and a domain-agnostic core | Accepted |
| [012](012-model-providers.md) | Local e5 embeddings, local Gemma 4 LLM (llama.cpp) | Accepted |
| [013](013-streamlit-ui.md) | Streamlit for the first chat UI | Accepted |
| [014](014-pdf-parser.md) | PyMuPDF as the default PDF parser | Accepted |
| [015](015-evaluation-results-as-files.md) | Evaluation datasets and results as files | Accepted |
| [016](016-auth-and-limits.md) | OIDC bearer tokens, in-process limits | Accepted |
| [017](017-second-domain.md) | Second domain, and what it changed in the core | Accepted |
| [018](018-observability.md) | Tracing, metrics, dashboards and alerts | Accepted |
| [019](019-structured-data.md) | Structured data, calculators and guarded Text2SQL | Accepted |
