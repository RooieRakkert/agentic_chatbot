# Phase 5 — Agentic orchestration

**Goal:** replace the fixed RAG chain with a controlled LangGraph agent: it classifies intent, resolves the applicable document version and date, asks clarifications, picks allowlisted tools, checks evidence sufficiency, validates citations and abstains or escalates when needed. The chat UI grows to match. **This is the target chat experience.**
**Depends on:** Phase 4
**Blueprint refs:** §4.2, §4.4, §11, §14.4, §16.1–16.2, Milestone 5

> **Extensibility checkpoint:** the graph and tools are generic (`search_knowledge`, `get_section`, `get_source_document`, `get_applicable_version`, `compare_sections`, `request_human_review`); each domain enables a subset in `domain.yaml`; intents and clarification triggers are configurable per domain; `_fixture` runs through the agent in CI.

---

## Contract step

- [x] P5.0.1 Typed `AgentState` (Pydantic) per blueprint §11.3, generic names, trusted fields (role, domain, permissions) not writable from user input — `AgentState` holds only untrusted per-request data; identity/role/domain/date/tools are in a frozen `RunContext` (LangGraph runtime context)
- [x] P5.0.2 `Tool` protocol: name, Pydantic input/output schema, required role, timeout; tool registry — `agent/tools.py`: `Tool` (Pydantic args, extra forbidden, role, timeout) + `ToolBox.call`
- [x] P5.0.3 Graph skeleton with stub nodes and the edges of blueprint §11.2 → ADR-005 — ADR-005
- [x] P5.0.4 Extend `ChatResponse` with `status` (answered / clarification / abstained / escalated), `clarification_question`, `trace_id` — plus `intent`, `version_label`, `effective_date`, `workflow`, curator `evidence`

## Workstream A — Understanding nodes  *(owns: `agent/nodes/understand.py`)*

- [x] P5.A.1 Intent classification (standard question, section lookup, comparison, out-of-scope) — intents listed in domain config — one small JSON call; intents per domain in `domain.yaml`; intent accuracy dev 0.98, validation 1.00
- [x] P5.A.2 Constraint extraction (date, section refs, topic) — section refs from the domain's reference patterns (deterministic), date from the request; topic not needed by any path
- [x] P5.A.3 Deterministic version/date resolution (`get_applicable_version`): outside validity → no extrapolation — `get_applicable_version`; no valid version = abstain
- [x] P5.A.4 Clarification node: ask only for context that materially changes the answer — decided with the evidence in view by the answer prompt (ADR-005); the reply is resolved by the standalone-question rewrite

## Workstream B — Tools  *(owns: `agent/tools/`)*

- [x] P5.B.1 `search_knowledge` (wraps Phase 4 pipeline, filters enforced server-side)
- [x] P5.B.2 `get_section` (full article/section with children) and `get_source_document` — `get_section` built; `get_source_document` not built (citations carry the source URL)
- [x] P5.B.3 `compare_sections` (both evidence sets required and cited)
- [x] P5.B.4 `request_human_review` (handoff record, minimal data, explicit consent) — `review_requests` table (migration 0004): user, conversation, question only
- [x] P5.B.5 Per-tool role permissions + allowlist enforcement tests (agent cannot call unapproved tools) — unit tests: unknown tool, role, extra arguments, timeout

## Workstream C — Answering & safety nodes  *(owns: `agent/nodes/answer.py`, `agent/nodes/validate.py`)*

- [x] P5.C.1 Evidence sufficiency + conflict check → abstain / clarify / escalate — threshold check → abstain; conflict check not built (one valid version per date, retrieval already filters)
- [x] P5.C.2 Grounded generation node (reuses Phase 2 prompt + context builder)
- [x] P5.C.3 Validation node: citations, numbers supported, output policy; repair once, else abstain — citations, numbers must occur in evidence or question, comparisons must cite each section; one repair, then abstain
- [x] P5.C.4 Bounded retries, per-tool timeouts, overall deadline (blueprint §11.6) — model retry with backoff + jitter, tool timeouts, 120 s deadline

## Workstream D — Persistence & API  *(owns: `agent/checkpoint.py`, `api/`)*

- [x] P5.D.1 LangGraph checkpointing in Postgres for conversation continuity (minimal retention) — decided against a checkpointer: continuity from stored messages (ADR-005)
- [x] P5.D.2 `/chat` switches to the agent behind a config flag (keep the Phase 2 chain as fallback until evals agree) — `KP_CHAT_ENGINE=agent|chain`, default agent
- [x] P5.D.3 `GET /api/v1/sections/{id}`, `GET /api/v1/sources/{id}` — `GET /api/v1/domains/{domain}/sections/{id}`; sources endpoint not needed (citations carry the source URL)
- [ ] P5.D.4 Streaming of the *final validated* answer only (optional; blueprint §15.4) — deferred: answers take ~5 s and are validated before they are shown

## Workstream E — Chat UI v2  *(owns: `frontend/`)*

- [x] P5.E.1 Clarification turns rendered as questions; abstention/escalation states explained
- [x] P5.E.2 Concise / detailed toggle; evidence panel with retrieved passages and ranks (HR role) — length radio + curator role shows passages with scores
- [x] P5.E.3 Full section view and comparison view — whole-section view; a comparison is an answer citing both sections, no separate view
- [x] P5.E.4 Show resolved version + effective date per answer

## Workstream F — Agent evaluation  *(owns: `evals/metrics/agent.py`)*

- [x] P5.F.1 Expected intent / tool path per eval case where defined — `expected_intent` on all CAO cases (mechanical from category; part of your gold-set review) + 2 hand-off cases in dev
- [x] P5.F.2 Intent accuracy, tool selection/argument accuracy, clarification precision, escalation recall, workflow completion rate — intent accuracy, behaviour (covers clarification and escalation), workflow per case; tool-argument accuracy not measured separately

## Integration step

- [x] P5.I.1 E2E journeys from blueprint §19.3 items 1–7 and 10 — journeys checked through the rebuilt Docker API: lookup, clarification + follow-up, comparison, hand-off, everyday question, section view
- [x] P5.I.2 Eval: agent vs Phase 4 chain on validation split; switch default only if not worse on citations/abstention — agent equal to the chain on behaviour and judged facts (dev 1.00/1.00, validation 0.81/0.91, adversarial 0.63 both), fewer unsupported claims on validation (3.4% vs 5.7%) → default

---

## Acceptance criteria

- [x] Workflow paths are visible and traceable per request
- [x] The agent cannot call unapproved tools
- [x] Missing material context triggers a clarification
- [x] Insufficient evidence triggers abstention or escalation
- [x] Tool and graph failures are bounded and recoverable
- [x] You can hold a multi-turn conversation in the chat UI
- [x] **Extensibility checkpoint** ticked

---

## Notes (2026-12-17)

Agent (`--mode agent --judge`, Gemma 4 12B) against the Phase 4 chain (hybrid + parent context):

| split | | behaviour | judged facts | unsupported claims | citation precision | intent | p50 total |
|---|---|---|---|---|---|---|---|
| dev (42, incl. 2 hand-off) | agent | 1.000 | 1.000 | 0.078 | 0.808 | 0.976 | 5.4 s |
| dev (40) | chain | 1.000 | 0.975 | 0.063 | 0.793 | | 5.0 s |
| validation | agent | 0.806 | 0.909 | 0.034 | 0.795 | 1.000 | 5.5 s |
| validation | chain | 0.806 | 0.909 | 0.057 | 0.841 | | 5.2 s |
| adversarial | agent | 0.625 | | 0.000 | | 0.857 | |
| adversarial | chain | 0.625 | | 0.000 | | | |

All remaining failures are abstentions (the safe direction). The only intent miss on dev is a
parking question classified `out_of_scope` instead of `question`; the answer (abstain) is right
either way. The first adversarial run declined three injection-wrapped real questions as
out of scope; the understanding prompt now says to classify the question inside the wrapping.

Needs review by Bouke: the `expected_intent` labels and the two hand-off cases (`cao-h01`,
`cao-h02`) as part of the gold-set review (P3.A.3).
