# ADR-010: Docker Compose and its limits

**Status:** Accepted (Phase 0)

## Context
We want a reproducible local and single-host environment without operating a cluster.

## Decision
Docker Compose runs the infrastructure. Phase 0 contains **only Postgres + pgvector**; MinIO,
Redis and workers are added in Phase 6 when something needs them (PLAN §7). The application
itself runs with `uv run` during development.

## Consequences
- `make up` is all a developer needs to start infrastructure.
- Compose gives no high availability, multi-node scheduling or autoscaling. That is
  acceptable for development and a single-host demo; Kubernetes would be a separate decision.
