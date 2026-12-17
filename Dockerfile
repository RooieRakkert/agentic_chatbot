# One image for the API, the chat UI and the `kp` CLI (docker compose picks the command).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" HF_HOME=/cache/huggingface
WORKDIR /app

# Dependencies first, so code changes do not reinstall them.
# The uv cache lives in a BuildKit cache mount, so it never ends up in an image layer.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY frontend ./frontend
COPY domains ./domains
COPY alembic.ini ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

RUN useradd --create-home app && mkdir -p /cache /app/data && chown app /cache /app/data
USER app
EXPOSE 8000 8501
CMD ["uvicorn", "knowledge_platform.api.main:build", "--factory", "--host", "0.0.0.0", "--port", "8000"]
