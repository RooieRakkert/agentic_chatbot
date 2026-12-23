# Phase 6 — Production hardening

**Goal:** make the system secure, observable, deployable and recoverable on a single host with Docker Compose.
**Depends on:** Phase 5 for the full scope; streams A, C and D can start after Phase 2.
**Blueprint refs:** §5, §14, §17, §18, §19.4–19.5, §20, Milestone 7

> **Extensibility checkpoint:** roles and tool permissions are configured per domain; dashboards and metrics are labelled by `domain_id`; MinIO slots in behind `BlobStore` with no pipeline changes; a corpus release is per domain and can be rolled back independently.

---

## Workstream A — CI/CD  *(owns: `.github/`, `Dockerfile`)*  — can start after Phase 2

- [x] P6.A.1 PR pipeline: lint, typecheck, unit, integration (service containers), dependency scan — lint, mypy, domain validation, unit + integration on a Postgres service container, pip-audit
- [x] P6.A.2 Docker image build + container scan; immutable tags — image built per commit (sha tag) and scanned with Trivy (fixable criticals fail)
- [x] P6.A.3 Release pipeline: migrate → deploy → smoke tests → locked eval → promote — `scripts/release.py` (backup → deploy → smoke test → locked eval + gates per domain → corpus release publish); stops at the first failing step
- [x] P6.A.4 Release gates from blueprint §13.6 wired to eval reports — `domains/<id>/evals/gates.yaml` (draft thresholds from the baseline, reviewer to confirm), `kp eval --gate`, `kp eval-gate`
- [x] P6.A.5 Fix the CI image scan: uv cache kept out of the image, secret scan skips third-party packages (PR #1)

## Workstream B — Identity & security  *(owns: `api/auth/`, `security/`)*

- [x] P6.B.1 Real authentication (OIDC or simple session auth — ADR); replaces dev stub behind the same `get_identity` — ADR-016: OIDC bearer tokens (JWKS), dev headers only in `KP_AUTH_MODE=dev`; the UI forwards a sign-in proxy's token. Open: which sign-in proxy, depends on the identity provider
- [x] P6.B.2 employee / hr / admin role checks on API and tools; admin endpoints separated — user / curator (= HR) / admin from a token claim via `KP_OIDC_ROLE_MAP`; `/api/v1/admin/*`; tool roles from Phase 5
- [x] P6.B.3 Rate limits + request-size limits (decide if Redis is needed now) — in-process (ADR-016: no Redis with one API process): per-user rate limit, body limit, bounded concurrency
- [x] P6.B.4 PII minimisation, log redaction, retention settings — message text never logged, redaction filter, `KP_RETENTION_DAYS` + `kp purge`
- [x] P6.B.5 Security test suite: auth bypass, role escalation, prompt injection (direct + via documents), cross-user conversation access, oversized input — `tests/integration/test_security.py` (16 tests) + adversarial eval split
- [x] P6.B.6 `docs/threat-model.md`

## Workstream C — Observability  *(owns: `observability/`, `infra/`, `docker-compose.observability.yml`)*  — logging can start after Phase 2

- [x] P6.C.1 Structured JSON logging with request/trace IDs — JSON lines with request id (`KP_LOG_FORMAT=json` in Docker)
- [x] P6.C.2 Langfuse: agent traces, prompt versions, token cost, eval scores — not adopted (ADR-018): traces via OpenTelemetry, prompt versions and eval scores in run files, tokens on spans and in Prometheus
- [x] P6.C.3 OpenTelemetry spans per blueprint §17.1 (avoid duplicating Langfuse) — `KP_OTEL_ENDPOINT`; spans for HTTP, agent steps, retrieval stages, model and tool calls; trace id in the response and stored message
- [x] P6.C.4 Prometheus metrics + Grafana dashboards (app, agent, retrieval, cost, ingestion) — `docker-compose.observability.yml`, dashboard `infra/grafana/dashboards/knowledge-platform.json`; ingestion (CLI jobs) stays on QA reports and the admin page
- [x] P6.C.5 Actionable alerts with runbook links — `infra/prometheus/alerts.yml` (6 rules, `promtool` checked); delivery needs an Alertmanager on the production host

## Workstream D — Infrastructure  *(owns: `docker-compose*.yml`, `infra/`, `workers/`)*

- [ ] P6.D.1 `MinioBlobStore` implementation; migrate blobs; local store kept for tests — deferred: on one host the blobs live on a backed-up volume; `BlobStore` is the seam when a second host or object storage is needed
- [ ] P6.D.2 Background ingestion/eval worker (Redis + one queue lib — ADR) only if long jobs block the API — not needed so far: ingestion and evaluation run as CLI jobs, not in the API
- [x] P6.D.3 Pinned images, non-root, resource limits, internal network, no public DB/Redis/MinIO ports — images pinned, non-root, memory limits, ports on 127.0.0.1 locally; the production overlay publishes only the proxy
- [x] P6.D.4 Caddy/Traefik TLS reverse proxy — Caddy in `docker-compose.prod.yml` (config validated; not run as a full stack yet)
- [x] P6.D.5 Corpus release publish/rollback command (blueprint §20.3) — `kp release create/publish/rollback/list`; retrieval answers only from the published release
- [x] P6.D.6 Backups for Postgres + blobs; **restore test** documented — `scripts/backup.py --verify`: restore check on 2026-12-17 passed (11 tables, identical counts)

## Workstream E — Resilience & runbooks  *(owns: `tests/load/`, `docs/runbooks/`)*

- [x] P6.E.1 Load test: concurrent chat; bounded concurrency with controlled 429/503 — 2026-12-17: 8 users × 2 questions, 16/16 OK, p95 37 s on one GPU; overload covered by `test_overload_is_a_controlled_503`
- [x] P6.E.2 Failure tests: LLM timeout, embedding slowdown, Redis/DB outage, worker crash, API restart mid-conversation — LLM outage, overload, DB outage (503 `database_unavailable`), restart mid-conversation (`tests/integration/test_failures.py`); no Redis or worker in this design
- [x] P6.E.3 Runbooks: deploy, rollback, corpus refresh, incident investigation from a trace — `docs/runbooks/`
- [ ] P6.E.4 Admin UI page: ingestion runs, corpus releases, eval comparisons, review queue (Streamlit, admin role only) — `frontend/pages/admin.py` has the hand-off queue and ingestion runs; open: corpus releases and eval comparisons (now only a caption pointing to `kp release list` and the report files)

---

## Acceptance criteria

- [x] Security test suite passes
- [x] No internal data service is publicly exposed
- [x] A backup has been restored in a documented test
- [x] Latency and error behaviour measured under load
- [x] An operator can diagnose a failed request from its trace
- [ ] **Extensibility checkpoint** ticked

---

## Notes (2026-12-17)

Built in two parts (8f16556, 4bb00d1). Still open: the rest of the admin page (E.4), MinIO (D.1)
and a background worker (D.2), the last two deferred until needed.

## First real release (2026-12-18)

- `scripts/release.py --label 2026-12-18 --kp-on-host --observability`: backup + restore check,
  deploy, smoke test and the locked test evals ran for real. CAO passed all gates (behavior
  0.867, judged facts 0.903, citation precision 0.727, unsupported 0.046) and was published.
- Geneesmiddelenreclame first missed behavior (0.80 < 0.85: two over-cautious abstentions). After
  the generic "reconsider once" fix (e565d93, measured on dev/validation only) its locked test
  passed (behavior 0.90, judged facts 1.0, unsupported 0.0) and it was published.
- Gates reviewed by Bouke (citation precision lowered to 0.70 after the first locked run).
- Docker Desktop dropped a long `docker compose exec` eval once; `--kp-on-host` avoids it.
