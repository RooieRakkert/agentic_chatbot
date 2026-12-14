# Phase 5 — Agentic orchestration

**Goal:** replace the fixed RAG chain with a controlled LangGraph agent: it classifies intent, resolves the applicable document version and date, asks clarifications, picks allowlisted tools, checks evidence sufficiency, validates citations and abstains or escalates when needed. The chat UI grows to match. **This is the target chat experience.**
**Depends on:** Phase 4
**Blueprint refs:** §4.2, §4.4, §11, §14.4, §16.1–16.2, Milestone 5

> **Extensibility checkpoint:** the graph and tools are generic (`search_knowledge`, `get_section`, `get_source_document`, `get_applicable_version`, `compare_sections`, `request_human_review`); each domain enables a subset in `domain.yaml`; intents and clarification triggers are configurable per domain; `_fixture` runs through the agent in CI.

---

## Contract step

- [ ] P5.0.1 Typed `AgentState` (Pydantic) per blueprint §11.3, generic names, trusted fields (role, domain, permissions) not writable from user input
- [ ] P5.0.2 `Tool` protocol: name, Pydantic input/output schema, required role, timeout; tool registry
- [ ] P5.0.3 Graph skeleton with stub nodes and the edges of blueprint §11.2 → ADR-005
- [ ] P5.0.4 Extend `ChatResponse` with `status` (answered / clarification / abstained / escalated), `clarification_question`, `trace_id`

## Workstream A — Understanding nodes  *(owns: `agent/nodes/understand.py`)*

- [ ] P5.A.1 Intent classification (standard question, section lookup, comparison, out-of-scope) — intents listed in domain config
- [ ] P5.A.2 Constraint extraction (date, section refs, topic)
- [ ] P5.A.3 Deterministic version/date resolution (`get_applicable_version`): outside validity → no extrapolation
- [ ] P5.A.4 Clarification node: ask only for context that materially changes the answer

## Workstream B — Tools  *(owns: `agent/tools/`)*

- [ ] P5.B.1 `search_knowledge` (wraps Phase 4 pipeline, filters enforced server-side)
- [ ] P5.B.2 `get_section` (full article/section with children) and `get_source_document`
- [ ] P5.B.3 `compare_sections` (both evidence sets required and cited)
- [ ] P5.B.4 `request_human_review` (handoff record, minimal data, explicit consent)
- [ ] P5.B.5 Per-tool role permissions + allowlist enforcement tests (agent cannot call unapproved tools)

## Workstream C — Answering & safety nodes  *(owns: `agent/nodes/answer.py`, `agent/nodes/validate.py`)*

- [ ] P5.C.1 Evidence sufficiency + conflict check → abstain / clarify / escalate
- [ ] P5.C.2 Grounded generation node (reuses Phase 2 prompt + context builder)
- [ ] P5.C.3 Validation node: citations, numbers supported, output policy; repair once, else abstain
- [ ] P5.C.4 Bounded retries, per-tool timeouts, overall deadline (blueprint §11.6)

## Workstream D — Persistence & API  *(owns: `agent/checkpoint.py`, `api/`)*

- [ ] P5.D.1 LangGraph checkpointing in Postgres for conversation continuity (minimal retention)
- [ ] P5.D.2 `/chat` switches to the agent behind a config flag (keep the Phase 2 chain as fallback until evals agree)
- [ ] P5.D.3 `GET /api/v1/sections/{id}`, `GET /api/v1/sources/{id}`
- [ ] P5.D.4 Streaming of the *final validated* answer only (optional; blueprint §15.4)

## Workstream E — Chat UI v2  *(owns: `frontend/`)*

- [ ] P5.E.1 Clarification turns rendered as questions; abstention/escalation states explained
- [ ] P5.E.2 Concise / detailed toggle; evidence panel with retrieved passages and ranks (HR role)
- [ ] P5.E.3 Full section view and comparison view
- [ ] P5.E.4 Show resolved version + effective date per answer

## Workstream F — Agent evaluation  *(owns: `evals/metrics/agent.py`)*

- [ ] P5.F.1 Expected intent / tool path per eval case where defined
- [ ] P5.F.2 Intent accuracy, tool selection/argument accuracy, clarification precision, escalation recall, workflow completion rate

## Integration step

- [ ] P5.I.1 E2E journeys from blueprint §19.3 items 1–7 and 10
- [ ] P5.I.2 Eval: agent vs Phase 4 chain on validation split; switch default only if not worse on citations/abstention

---

## Acceptance criteria

- [ ] Workflow paths are visible and traceable per request
- [ ] The agent cannot call unapproved tools
- [ ] Missing material context triggers a clarification
- [ ] Insufficient evidence triggers abstention or escalation
- [ ] Tool and graph failures are bounded and recoverable
- [ ] You can hold a multi-turn conversation in the chat UI
- [ ] **Extensibility checkpoint** ticked
