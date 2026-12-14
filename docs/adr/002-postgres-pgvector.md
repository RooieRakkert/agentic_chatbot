# ADR-002: PostgreSQL + pgvector as the single store

**Status:** Accepted (Phase 0)

## Context
We need relational metadata (documents, versions, sections), full-text search and vector
search. A separate vector database would mean two stores to keep consistent.

## Decision
PostgreSQL with the pgvector extension is the system of record for metadata, chunks,
embeddings (Phase 2) and full-text indexes (Phase 4). Schema changes go through Alembic.
Every content table is reachable from a `domain_id` (see ADR-011).

## Consequences
- One transactional store; hybrid search can be a single SQL query.
- Fine for this corpus size. Revisit if corpus size, isolation or throughput outgrow it.
- Image pinned: `pgvector/pgvector:1.0.0-pg17` (Compose and CI use the same one).
