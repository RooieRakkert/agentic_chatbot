# Phase 6 — Production hardening

**Goal:** make the system secure, observable, deployable and recoverable on a single host with Docker Compose.
**Depends on:** Phase 5 for the full scope; streams A, C and D can start after Phase 2.
**Blueprint refs:** §5, §14, §17, §18, §19.4–19.5, §20, Milestone 7

> **Extensibility checkpoint:** roles and tool permissions are configured per domain; dashboards and metrics are labelled by `domain_id`; MinIO slots in behind `BlobStore` with no pipeline changes; a corpus release is per domain and can be rolled back independently.

---

## Workstream A — CI/CD  *(owns: `.github/`, `Dockerfile`)*  — can start after Phase 2

- [ ] P6.A.1 PR pipeline: lint, typecheck, unit, integration (service containers), dependency scan
- [ ] P6.A.2 Docker image build + container scan; immutable tags
- [ ] P6.A.3 Release pipeline: migrate → deploy → smoke tests → locked eval → promote
- [ ] P6.A.4 Release gates from blueprint §13.6 wired to eval reports

## Workstream B — Identity & security  *(owns: `api/auth/`, `security/`)*

- [ ] P6.B.1 Real authentication (OIDC or simple session auth — ADR); replaces dev stub behind the same `get_identity`
- [ ] P6.B.2 employee / hr / admin role checks on API and tools; admin endpoints separated
- [ ] P6.B.3 Rate limits + request-size limits (decide if Redis is needed now)
- [ ] P6.B.4 PII minimisation, log redaction, retention settings
- [ ] P6.B.5 Security test suite: auth bypass, role escalation, prompt injection (direct + via documents), cross-user conversation access, oversized input
- [ ] P6.B.6 `docs/threat-model.md`

## Workstream C — Observability  *(owns: `observability/`, `infra/`, `docker-compose.observability.yml`)*  — logging can start after Phase 2

- [ ] P6.C.1 Structured JSON logging with request/trace IDs
- [ ] P6.C.2 Langfuse: agent traces, prompt versions, token cost, eval scores
- [ ] P6.C.3 OpenTelemetry spans per blueprint §17.1 (avoid duplicating Langfuse)
- [ ] P6.C.4 Prometheus metrics + Grafana dashboards (app, agent, retrieval, cost, ingestion)
- [ ] P6.C.5 Actionable alerts with runbook links

## Workstream D — Infrastructure  *(owns: `docker-compose*.yml`, `infra/`, `workers/`)*

- [ ] P6.D.1 `MinioBlobStore` implementation; migrate blobs; local store kept for tests
- [ ] P6.D.2 Background ingestion/eval worker (Redis + one queue lib — ADR) only if long jobs block the API
- [ ] P6.D.3 Pinned images, non-root, resource limits, internal network, no public DB/Redis/MinIO ports
- [ ] P6.D.4 Caddy/Traefik TLS reverse proxy
- [ ] P6.D.5 Corpus release publish/rollback command (blueprint §20.3)
- [ ] P6.D.6 Backups for Postgres + blobs; **restore test** documented

## Workstream E — Resilience & runbooks  *(owns: `tests/load/`, `docs/runbooks/`)*

- [ ] P6.E.1 Load test: concurrent chat; bounded concurrency with controlled 429/503
- [ ] P6.E.2 Failure tests: LLM timeout, embedding slowdown, Redis/DB outage, worker crash, API restart mid-conversation
- [ ] P6.E.3 Runbooks: deploy, rollback, corpus refresh, incident investigation from a trace
- [ ] P6.E.4 Admin UI page: ingestion runs, corpus releases, eval comparisons, review queue (Streamlit, admin role only)

---

## Acceptance criteria

- [ ] Security test suite passes
- [ ] No internal data service is publicly exposed
- [ ] A backup has been restored in a documented test
- [ ] Latency and error behaviour measured under load
- [ ] An operator can diagnose a failed request from its trace
- [ ] **Extensibility checkpoint** ticked
