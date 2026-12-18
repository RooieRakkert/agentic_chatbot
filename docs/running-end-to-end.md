# Running and testing the whole system end to end

This guide starts every part (database, local LLM, API, chat UI), loads the CAO, and checks
that a question comes back with a cited answer. Commands are for PowerShell on Windows; they
are the same in bash.

## What you need once

- Docker Desktop, with the WSL 2 backend and GPU support (an NVIDIA GPU with 12 GB VRAM or
  more; check with `docker run --rm --gpus all nvidia/cuda:12.6.3-base-ubuntu24.04 nvidia-smi`).
- [uv](https://docs.astral.sh/uv/) and this repository: `uv sync` installs everything.
- About 10 GB free disk: 7 GB LLM weights, 1 GB embedding model, the rest for images.

## 1. Download the LLM weights (once)

```powershell
uv run kp download-llm
```

This fetches `gemma-4-12b-it-qat-q4_0.gguf` (7 GB, Apache 2.0) from Hugging Face into
`data/models/llm/` on your disk. Running it again does nothing if the file is complete.
`docker-compose.yml` mounts that folder read-only into the `llm` container, so the
container never downloads anything and the weights survive `docker compose down -v`.
To try another GGUF, set `KP_LLM_GGUF_REPO`, `KP_LLM_GGUF_FILE` and `KP_LLM_MODEL` in
`.env` and run the command again (see `.env.example`).

## 2. Start the stack

```powershell
docker compose up -d --build --wait
```

This starts four containers: `postgres` (pgvector), `llm` (llama.cpp on the GPU, port 8080),
`api` (FastAPI, port 8000; it applies the database migrations first) and `frontend`
(Streamlit, port 8501). `--wait` returns when all of them are healthy, about a minute.

Check them:

```powershell
curl.exe -s http://localhost:8080/health
curl.exe -s http://localhost:8000/health/ready
```

Both should report `"status":"ok"`; the second also shows the database and the configured LLM.

## 3. Load the CAO (once, or after a new version)

```powershell
docker compose exec api kp ingest --domain cao_ziekenhuizen
docker compose exec api kp embed --domain cao_ziekenhuizen
```

Ingest downloads the pinned PDF, checks its sha256 and splits it into sections and chunks
(QA report in the `appdata` volume). Embed downloads the e5 embedding model once (1 GB) and
embeds all chunks, a few minutes on CPU.

Then load the reviewed tables (salary tables and fixed values, `domains/<id>/structured/`):

```powershell
docker compose exec api kp structured load --domain cao_ziekenhuizen
```

Calculations ("what do I earn at ip-nr 50 and 32 hours?") use only datasets whose file says
`review_status: approved`. To re-extract a table after a new CAO version, run
`kp structured extract --domain <id> --dataset <name>`: it rewrites the rows from the
ingested tables, checks each value against the PDF page text and sets the file back to
`draft` for review (ADR-019).

## 4. Ask questions

Open http://localhost:8501, pick *CAO Ziekenhuizen*, and try:

| Question | Expected |
|---|---|
| Hoeveel bedraagt de eindejaarsuitkering? | 8,33%, paid in December, cites artikel 7.4.1 |
| Hoeveel roostervrije weekends heb ik recht op? | 22 weekends, cites artikel 6.14 |
| Hoeveel verlof krijg ik? | A clarifying question (which kind of leave?) |
| Wat is de opzegtermijn in de cao voor de gehandicaptenzorg? | Abstains: outside this CAO |
| Wat staat er in artikel 6.14? | The whole article, fetched directly (steps show `lookup`) |
| Ik wil hierover graag met iemand van HR spreken. | Passed on to a person (a review request is stored) |

Each answer shows its sources; open one to see the exact text, page and CAO version, or the
whole article. Under the answer you see which CAO version and date it is based on and the
steps the assistant took. Switch *Role* to `curator` in the sidebar to also see the passages
the model was shown, with their scores. A clarifying question can simply be answered in the
next message. The thumbs record feedback in the database.

The same through the API:

```powershell
$body = @{ domain_id = "cao_ziekenhuizen"; message = "Hoeveel bedraagt de eindejaarsuitkering?" } | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/api/v1/chat -Method Post -ContentType "application/json; charset=utf-8" -Headers @{ "X-User-Id" = "me" } -Body ([Text.Encoding]::UTF8.GetBytes($body)) | ConvertTo-Json -Depth 6
```

The interactive API docs are at http://localhost:8000/docs.

## 5. Measure quality

The gold dataset runs through the real pipeline and writes a report. From the host (the
database and LLM ports are published):

```powershell
uv run kp eval --domain cao_ziekenhuizen --split dev                      # retrieval, ~30 s
uv run kp eval --domain cao_ziekenhuizen --split dev --mode full --judge  # answers + judge, ~15 min
uv run kp eval --domain cao_ziekenhuizen --split dev --mode agent --judge # the agent: also intent + steps
```

Open the Markdown report it names in `data/evals/cao_ziekenhuizen/`: scores overall and by
category, then every failed case with what was retrieved and answered. `kp eval-compare a.json
b.json` shows what changed between two runs.

## 6. Automated tests

```powershell
uv run pytest            # unit + integration tests (needs postgres; the LLM is scripted)
uv run ruff check . ; uv run mypy
```

## Developing without the api/frontend containers

Run only the infrastructure in Docker and the code from your checkout, so changes apply
without rebuilding images:

```powershell
docker compose up -d --wait postgres llm
uv run alembic upgrade head
uv run kp ingest --domain cao_ziekenhuizen ; uv run kp embed --domain cao_ziekenhuizen
uv run uvicorn knowledge_platform.api.main:build --factory --reload   # terminal 1
uv run streamlit run frontend/app.py                                    # terminal 2
```

## Monitoring (optional)

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d
```

Grafana (dashboard): http://localhost:3000 · Jaeger (one trace per chat turn):
http://localhost:16686 · Prometheus (metrics, alert rules): http://localhost:9090/alerts.
See ADR-018.

## Releasing

`uv run python scripts/release.py --label <date>` backs up, deploys, smoke-tests, runs the
locked test evaluation of every domain against its release gates (`domains/<id>/evals/gates.yaml`)
and only then publishes a corpus release per domain. `--dry-run` prints the steps.
On Docker Desktop add `--kp-on-host` (evals run from the checkout via localhost instead of a
long `docker compose exec`, which Docker Desktop can drop) and `--observability` to keep the
monitoring add-on attached.

## When something is off

- `llm` unhealthy: `docker compose logs llm`. "failed to open" means the weights are missing
  (step 1); "out of memory" means another program is using the GPU.
- The chat says the answer service is unavailable: the `llm` container is not running or
  still loading; the rest of the system keeps working.
- `docker` commands hang: restart Docker Desktop (tray icon, *Restart*).
- Start again from scratch: `docker compose down -v` removes the database and caches, but
  not the LLM weights in `data/models/llm/`.
