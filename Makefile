# Developer commands. Each target is a thin wrapper, so you can also run the command directly.
.PHONY: install lint format typecheck test check up down migrate

install:  ## Create .venv and install all dependencies from uv.lock
	uv sync

lint:  ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

format:  ## Auto-fix lint issues and format code
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

test:  ## Unit + integration tests (integration tests need `make up`)
	uv run pytest

check: lint typecheck test  ## Everything CI runs

up:  ## Start Postgres and wait until it is healthy
	docker compose up -d --wait

down:
	docker compose down

migrate:  ## Apply database migrations to the dev database
	uv run alembic upgrade head
