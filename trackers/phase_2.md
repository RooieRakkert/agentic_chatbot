# Phase 2 — Walking skeleton: RAG chat

**Goal:** the first end-to-end loop. You open a chat UI, ask a Dutch question, and get an answer grounded in retrieved chunks with validated citations. Simple vector search, no agent yet.
**Depends on:** Phase 1
**Blueprint refs:** §4.1, §4.3, §8.9, §10.4, §10.7, §14.2–14.3, §15, §16.1, Milestone 2

> **Extensibility checkpoint:** the API takes a `domain_id`; the UI has a domain selector populated from the registry; the prompt template is generic with domain fragments (persona, disclaimer, scope) injected from the domain pack; the `_fixture` domain can be chatted with.

---

## Contract step

- [ ] P2.0.1 Freeze `ChatRequest` / `ChatResponse` / `Citation` / `Evidence` (blueprint §15.2–15.3, plus `domain_id`)
- [ ] P2.0.2 Define `Retriever` protocol: `retrieve(query, domain_id, filters, k) -> list[Evidence]`
- [ ] P2.0.3 Define `Identity` (user_id, role) and the `get_identity` FastAPI dependency — dev stub reads a header; role never comes from the body or prompt
- [ ] P2.0.4 Migration: `chunk_embeddings` (model, version, dims), `conversations`, `messages`, `feedback`
- [ ] P2.0.5 Publish OpenAPI spec so the UI stream can start against it

## Workstream A — Embeddings & vector search  *(owns: `ingestion/embeddings.py`, `retrieval/vector.py`)*

- [ ] P2.A.1 `Embedder` implementation for the chosen provider (batching, retry with backoff, dimension check) → ADR-012 (embeddings part)
- [ ] P2.A.2 `kp embed --domain <id>`: idempotent, versioned by model + revision
- [ ] P2.A.3 Exact (no index) pgvector search with domain + version-validity filters enforced server-side
- [ ] P2.A.4 Simple exact-identifier filter path (e.g. "artikel 4.3" → section label match), pattern from domain config
- [ ] P2.A.5 Retrieval smoke test: 5 known questions return expected sections

## Workstream B — Generation & citation validation  *(owns: `generation/`, `prompts/`)*

- [ ] P2.B.1 `LLMClient` implementation for the chosen provider (timeouts, retries, token usage captured) → ADR-012 (LLM part)
- [ ] P2.B.2 Generic answer prompt as a versioned file: evidence is untrusted data, answer only from evidence, cite evidence IDs, Dutch output; domain fragments injected
- [ ] P2.B.3 Context builder: bounded, deduplicated evidence package with IDs and metadata
- [ ] P2.B.4 Citation validator: every cited ID must be in the evidence package; metadata comes from DB, never from the model
- [ ] P2.B.5 Abstain path: no/weak evidence or out-of-scope → controlled abstention message from domain config
- [ ] P2.B.6 Unit tests with a fake `LLMClient` (invalid ID rejected, no evidence → abstain)

## Workstream C — API  *(owns: `api/`)*

- [ ] P2.C.1 FastAPI app, `/health/live`, `/health/ready`
- [ ] P2.C.2 `POST /api/v1/chat` (retrieve → build context → generate → validate), request IDs, input length limits, stable error codes
- [ ] P2.C.3 `GET /api/v1/domains`, `GET /api/v1/conversations/{id}`, `POST /api/v1/feedback`
- [ ] P2.C.4 Contract tests against the OpenAPI spec; provider outage → controlled error

## Workstream D — Chat UI  *(owns: `frontend/`)*  — can start right after P2.0.5 using a mocked API

- [ ] P2.D.1 Streamlit chat (`st.chat_message`, history), talks only to the API → ADR-013
- [ ] P2.D.2 Domain selector + visible "indexed version / valid period" banner
- [ ] P2.D.3 Citation cards (section label, title, page, link to original, supporting quote)
- [ ] P2.D.4 Thumbs up/down feedback; "information, not individual legal advice" notice (text from domain pack)
- [ ] P2.D.5 Clear error and abstention states

## Integration step

- [ ] P2.I.1 `docker-compose` adds `api` and `frontend` services; `make up` starts the full skeleton
- [ ] P2.I.2 E2E test: answerable question → cited answer; out-of-scope (CAO UMC) → abstention; fake evidence ID → rejected
- [ ] P2.I.3 E2E test on `_fixture` domain through the same API

---

## Acceptance criteria

- [ ] You can ask a question in the chat UI and receive a grounded answer
- [ ] At least one verifiable citation when evidence exists
- [ ] Invalid or missing citations are rejected server-side
- [ ] Out-of-scope questions do not get fabricated answers
- [ ] **Extensibility checkpoint** ticked
