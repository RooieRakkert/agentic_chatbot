# ADR-001: Modular monolith

**Status:** Accepted (Phase 0)

## Context
The system has distinct concerns (ingestion, retrieval, generation, agent, API) but one
developer, one small corpus and no independent scaling needs yet. Microservices would add
network calls, deployment units and failure modes without a measured benefit.

## Decision
One Python package, `knowledge_platform`, with one sub-package per concern. Sub-packages talk
through the shared `contracts/` (Pydantic models and Protocols), not through each other's
internals. Long-running work (ingestion) runs as a CLI first and becomes a worker in Phase 6.

## Consequences
- Simple to run, debug and test; one dependency set.
- Boundaries are kept by convention and contracts, so a component can be extracted into a
  service later if a real need appears.
- Discipline needed: no reaching into another sub-package's private modules.
