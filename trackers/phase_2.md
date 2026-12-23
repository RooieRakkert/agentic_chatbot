# Phase 2 — Walking skeleton: RAG chat

**Goal:** the first end-to-end loop. You open a chat UI, ask a Dutch question, and get an answer grounded in retrieved chunks with validated citations. Simple vector search, no agent yet.
**Depends on:** Phase 1
**Blueprint refs:** §4.1, §4.3, §8.9, §10.4, §10.7, §14.2–14.3, §15, §16.1, Milestone 2

> **Extensibility checkpoint:** the API takes a `domain_id`; the UI has a domain selector populated from the registry; the prompt template is generic with domain fragments (persona, disclaimer, scope) injected from the domain pack; the `_fixture` domain can be chatted with.

---

## Contract step

- [x] P2.0.1 Freeze `ChatRequest` / `ChatResponse` / `Citation` / `Evidence` (blueprint §15.2–15.3, plus `domain_id`)
- [x] P2.0.2 Define `Retriever` protocol: `retrieve(query, domain_id, filters, k) -> list[Evidence]`
- [x] P2.0.3 Define `Identity` (user_id, role) and the `get_identity` FastAPI dependency — dev stub reads a header; role never comes from the body or prompt
- [x] P2.0.4 Migration: `chunk_embeddings` (model, version, dims), `conversations`, `messages`, `feedback`
- [x] P2.0.5 Publish OpenAPI spec so the UI stream can start against it

## Workstream A — Embeddings & vector search  *(owns: `ingestion/embeddings.py`, `retrieval/vector.py`)*

- [x] P2.A.1 `Embedder` implementation for the chosen provider (batching, retry with backoff, dimension check) → ADR-012 (embeddings part)
- [x] P2.A.2 `kp embed --domain <id>`: idempotent, versioned by model + revision
- [x] P2.A.3 Exact (no index) pgvector search with domain + version-validity filters enforced server-side
- [x] P2.A.4 Simple exact-identifier filter path (e.g. "artikel 4.3" → section label match), pattern from domain config
- [x] P2.A.5 Retrieval smoke test: 5 known questions return expected sections

## Workstream B — Generation & citation validation  *(owns: `generation/`, `prompts/`)*

- [x] P2.B.1 `LLMClient` implementation for the chosen provider (timeouts, retries, token usage captured) → ADR-012 (LLM part)
- [x] P2.B.2 Generic answer prompt as a versioned file: evidence is untrusted data, answer only from evidence, cite evidence IDs, Dutch output; domain fragments injected
- [x] P2.B.3 Context builder: bounded, deduplicated evidence package with IDs and metadata
- [x] P2.B.4 Citation validator: every cited ID must be in the evidence package; metadata comes from DB, never from the model
- [x] P2.B.5 Abstain path: no/weak evidence or out-of-scope → controlled abstention message from domain config
- [x] P2.B.6 Unit tests with a fake `LLMClient` (invalid ID rejected, no evidence → abstain)

## Workstream C — API  *(owns: `api/`)*

- [x] P2.C.1 FastAPI app, `/health/live`, `/health/ready`
- [x] P2.C.2 `POST /api/v1/chat` (retrieve → build context → generate → validate), request IDs, input length limits, stable error codes
- [x] P2.C.3 `GET /api/v1/domains`, `GET /api/v1/conversations/{id}`, `POST /api/v1/feedback`
- [x] P2.C.4 Contract tests against the OpenAPI spec; provider outage → controlled error

## Workstream D — Chat UI  *(owns: `frontend/`)*  — can start right after P2.0.5 using a mocked API

- [x] P2.D.1 Streamlit chat (`st.chat_message`, history), talks only to the API → ADR-013
- [x] P2.D.2 Domain selector + visible "indexed version / valid period" banner
- [x] P2.D.3 Citation cards (section label, title, page, link to original, supporting quote)
- [x] P2.D.4 Thumbs up/down feedback; "information, not individual legal advice" notice (text from domain pack)
- [x] P2.D.5 Clear error and abstention states

## Integration step

- [x] P2.I.1 `docker-compose` adds `api` and `frontend` services; `make up` starts the full skeleton
- [x] P2.I.2 E2E test: answerable question → cited answer; out-of-scope (CAO UMC) → abstention; fake evidence ID → rejected
- [x] P2.I.3 E2E test on `_fixture` domain through the same API

---

## Acceptance criteria

- [x] You can ask a question in the chat UI and receive a grounded answer
- [x] At least one verifiable citation when evidence exists
- [x] Invalid or missing citations are rejected server-side
- [x] Out-of-scope questions do not get fabricated answers
- [x] **Extensibility checkpoint** ticked

---

## Notes (Phase 2)

- **LLM (revised 2026-12-16, Bouke):** fully local and free. Gemma 4 12B (Apache 2.0,
  Google's QAT 4-bit GGUF) on llama.cpp in Docker on the GPU, ~48 tokens/s (ADR-012).
  Real end-to-end answers on the CAO through the API: 6.1 (1878 uur, 36 uur/week), 7.4.1
  (8,33%, december), 6.14 (22 weekends) answered with correct citations; UMC question,
  prompt injection and the 2023 question abstain; "Hoeveel verlof krijg ik?" asks a
  clarifying question. "Weekend/nacht" answered from overtime articles instead of 9.3/9.4:
  retrieval, for Phase 4. The Anthropic plugin remains as an option, never called for real.
  Without a running LLM the API returns `503 llm_unavailable` (verified, also in Docker).
- **P2.0.5:** FastAPI publishes the OpenAPI spec at `/openapi.json` (`/docs` for the UI).
- **P2.A.1:** local `intfloat/multilingual-e5-base` on CPU (ADR-012). 869 CAO child chunks
  embed in about 2 minutes. No retry/backoff needed for a local model.
- **P2.A.5 smoke results (CAO):** "artikel 6.14" returns 6.14 first (exact match, score 1.0);
  questions on working hours, overtime and holiday pay return 6.1, 6.16, 7.5.1 and 11.5.1.
  The UMC question still finds 7.4.1 at about 0.83: E5 scores are compressed, so the score
  threshold can't stop out-of-scope questions. The prompt's scope rules and the citation
  validator do that (ADR-012). "Hoeveel verlofuren per jaar" ranks 12.5.3 (balansverlof)
  first rather than the basic holiday entitlement: a job for hybrid retrieval (Phase 4).
- **P2.B.4:** the model cites passage labels (E1, E2...), never IDs or metadata. Unknown
  labels, no citations or an empty answer become an abstention. Inline markers are
  renumbered [1], [2]... to match the citation cards.
- **P2.C.2:** error body `{"error": {"code", "message", "request_id"}}`, codes
  `invalid_request`, `unauthenticated`, `not_found`, `llm_unavailable`, `internal_error`.
  `X-Request-ID` is echoed (or generated). Identity is a dev stub from `X-User-Id` /
  `X-User-Role` headers; an extra `role` field in the body is rejected (422).
- **P2.I.1:** `docker compose up -d --build --wait` runs Postgres, API (migrates on start)
  and UI. There is no `make` on Windows, so the README gives the plain commands too.
- **P2.I.2/3:** `tests/integration/test_chat_api.py` runs the `_fixture` domain through the
  real API and database with a scripted LLM (cited answer, exact reference, invented
  evidence ID rejected, out-of-scope abstention, no-evidence abstention without an LLM call,
  version by question date, conversation + feedback, LLM outage, error codes). The same
  checks ran against the real CAO data through the API (scripted LLM): 6.14 cited from the
  database with page 48, UMC abstains with the Dutch abstention message, `E99` rejected.
  Since then also run with the real local model (see the LLM note above).
- Citations carry `version_label` because one document has several versions; the
  document title is stored once per document.
