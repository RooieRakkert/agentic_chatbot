# Knowledge Platform

An evidence-grounded, agentic knowledge assistant: you ask a question in a chat UI, the agent
retrieves the exact source passages, and answers with verifiable citations (or asks a
clarifying question, or abstains).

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

## Layout

```text
src/knowledge_platform/
├── contracts/   # Pydantic models + Protocols every component codes against
├── config/      # settings (env vars with KP_ prefix)
├── domains/     # domain-pack loader + plugin registry (no domain content!)
├── db/          # SQLAlchemy models, repositories, Alembic migrations
├── ingestion/   # acquire -> validate -> parse -> normalise -> structure -> chunk -> store
├── storage/     # blob store for original source files
└── cli.py       # `kp` command
domains/         # domain packs: one folder per domain (content, not code)
tests/           # unit/ and integration/ (disposable test database)
docs/            # ADRs, scope, guides
```

More packages (retrieval, generation, agent, api, frontend) arrive phase by phase.

## Ground rules

1. Nothing under `src/` mentions a specific domain. A test enforces this
   (word list in `pyproject.toml` under `[tool.knowledge_platform]`).
2. Schema changes go through Alembic migrations.
3. Source PDFs, `data/` and `.env` are never committed.
4. Tick the task in `trackers/phase_X.md` in the same change that completes it.
