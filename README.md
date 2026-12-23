# Knowledge Platform

An evidence-grounded, agentic knowledge assistant: you ask a question in a chat UI, the agent
retrieves the exact source passages, and answers with verifiable citations (or asks a
clarifying question, or abstains).

![Demo: two questions about the hospital CAO (one answered with a calculation) and one about the medicines advertising code, each answered with citations](docs/images/chat-demo.gif)

The core is **domain-agnostic**. Each knowledge domain is a folder in [`domains/`](domains/).
The first domain is the Dutch hospital collective labour agreement
([`domains/cao_ziekenhuizen/`](domains/cao_ziekenhuizen/)); adding another domain is
configuration work, not a rewrite ([how](docs/adding-a-domain.md)).

- **Design:** [`cao_ziekenhuizen_agentic_ai_blueprint.md`](cao_ziekenhuizen_agentic_ai_blueprint.md) (the what and why)
- **Plan:** [`PLAN.md`](PLAN.md) (the order and how) and progress in [`trackers/`](trackers/)
- **Decisions:** [`docs/adr/`](docs/adr/) · **Scope:** [`docs/scope.md`](docs/scope.md)

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Docker Desktop](https://www.docker.com/products/docker-desktop/) and `make`
(on Windows: `winget install ezwinports.make`, or run the commands from the `Makefile` by hand).

```bash
git clone <repo-url> && cd agentic_chatbot
cp .env.example .env      # optional: defaults work with docker-compose.yml
make install up test      # install deps, start Postgres, run all tests
uv run kp domains validate
```

## Commands

| Command | What it does |
|---|---|
| `make install` | Create `.venv` and install dependencies from `uv.lock` |
| `make up` / `make down` | Start / stop Postgres + pgvector (Docker) |
| `make migrate` | Apply database migrations to the dev database |
| `make test` | Unit + integration tests (integration tests skip if Postgres is down) |
| `make lint` / `make format` | Ruff lint + format check / auto-fix |
| `make typecheck` | mypy (strict) on `src/` |
| `make check` | Everything CI runs |
| `uv run kp --help` | Command line (`kp domains list`, `kp domains validate`) |
| `uv run kp ingest --domain <id>` | Ingest a domain's sources; QA report in `data/reports/<id>/` (`--force` to redo unchanged sources) |
| `uv run kp download-llm` | Download the local LLM weights once into `data/models/llm/` (mounted into the `llm` container) |
| `uv run kp embed --domain <id>` | Embed the domain's searchable chunks (downloads the model once, about 1 GB) |
| `uv run uvicorn knowledge_platform.api.main:build --factory` | API on http://localhost:8000 (docs at `/docs`) |
| `uv run streamlit run frontend/app.py` | Chat UI on http://localhost:8501 |
| `uv run kp eval --domain <id> --split dev [--mode full --judge]` | Evaluate on the gold dataset; reports in `data/evals/<id>/` |
| `uv run kp eval-compare <run1.json> <run2.json>` | Compare two evaluation runs |
| `docker compose up -d --build --wait` | The whole stack in Docker: Postgres, LLM, API, UI |

Answers come from a local open-weight model (Gemma 4 12B, [ADR-012](docs/adr/012-model-providers.md))
served by llama.cpp on the GPU. `uv run kp download-llm` stores the 7 GB weights once in
`data/models/llm/`; `docker compose up -d llm` serves them from there. Without it, everything
else works and the chat shows a clear "answer service unavailable" error.

**Run and test the whole system:** [docs/running-end-to-end.md](docs/running-end-to-end.md).

## Layout

```text
src/knowledge_platform/
├── contracts/   # Pydantic models + Protocols every component codes against
├── config/      # settings (env vars with KP_ prefix)
├── domains/     # domain-pack loader + plugin registry (no domain content!)
├── db/          # SQLAlchemy models, repositories, Alembic migrations
├── ingestion/   # acquire -> validate -> parse -> normalise -> structure -> chunk -> store
├── storage/     # blob store for original source files
├── embedding/   # embedder plugins (local e5, test hashing)
├── retrieval/   # question -> evidence: exact refs, vector + BM25, RRF, optional rerank
├── generation/  # answer pipeline, prompt, evidence package, LLM client, citation validation
├── agent/       # LangGraph workflow: understand, version, tools, check, answer, validate
├── chat/        # one chat turn: run the agent (or the chain) and store it
├── evaluation/  # gold-set runner, metrics, LLM judge, reports
├── api/         # FastAPI app
└── cli.py       # `kp` command
frontend/        # Streamlit chat UI (talks only to the API)
domains/         # domain packs: one folder per domain (content, not code)
tests/           # unit/ and integration/ (disposable test database)
docs/            # ADRs, scope, guides
```

More packages (agent, tools) arrive phase by phase.

## Ground rules

1. Nothing under `src/` mentions a specific domain. A test enforces this
   (word list in `pyproject.toml` under `[tool.knowledge_platform]`).
2. Schema changes go through Alembic migrations.
3. Source PDFs, `data/` and `.env` are never committed.
4. Tick the task in `trackers/phase_X.md` in the same change that completes it.
