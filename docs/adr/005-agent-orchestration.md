# ADR-005: Agent: a fixed LangGraph workflow, model only for understanding and writing

**Status:** Accepted (Phase 5)

## Context
The fixed chain (retrieve, generate, validate) answers single questions well but cannot tell
a section lookup from a comparison, hand a question to a person, follow up on its own
clarifying question, or refuse a date for which no document version is valid. The blueprint
(§11) asks for an agent that classifies, routes, uses approved tools and escalates, without
being free to plan or call arbitrary tools. The model is a 12B local model: every extra model
call costs one to five seconds and adds a chance of a wrong turn.

## Decision
- **A fixed LangGraph `StateGraph`** (`agent/graph.py`):
  `understand → resolve_version → search | lookup | compare | handoff | decline`, then
  `check_evidence → generate → validate`, with one repair loop from `validate` back to
  `generate`. The model is called only in `understand` (one small JSON call: intent and a
  standalone question) and `generate` (the Phase 2-4 answer prompt). Routing, tool choice,
  version resolution, thresholds and validation are deterministic Python.
- **Trusted and untrusted state are separate.** `AgentState` holds only per-request data the
  nodes write (intent, evidence, answer, workflow). Identity, role, domain, date and the tool box
  live in a frozen `RunContext` passed as LangGraph's runtime context: no node, model output or
  message can change them.
- **Tools** (`agent/tools.py`) have generic names (`search_knowledge`, `get_section`,
  `compare_sections`, `get_applicable_version`, `request_human_review`), a Pydantic input
  model (extra fields refused), a minimum role and a timeout. `ToolBox.call` is the only way to
  run one and checks, on every call, that the domain enables it and the caller's role allows it;
  every attempt is traced. Domains choose `intents` and `enabled_tools` in `domain.yaml`; each
  intent needs its tools, checked when the pack loads. `get_source_document` was not built:
  every citation already carries its source URL.
- **Clarification is decided with the evidence in view**, by the answer prompt, not before
  retrieval: whether "how much leave do I get" is ambiguous depends on what the documents
  distinguish. The follow-up turn is resolved by `understand`, which rewrites the reply
  ("32 uur") into a standalone question using the last six messages. With no history the
  question is never rewritten, so retrieval sees the user's own words.
- **Version resolution** asks `get_applicable_version` for the versions valid on the question
  date; none means abstaining, never extrapolating. The answer shows the version and date.
- **Validation** after generation: citations must exist (Phase 2), every number in the answer
  must occur in the evidence shown or in the question, and a comparison must cite each compared
  section. One repair attempt with the problem stated, then abstain.
- **Hand-off** only when the user asks for a person (intent `handoff`, which is the consent):
  a `review_requests` row with user, conversation and question, nothing else.
- **Failure behaviour:** model calls retry once with exponential backoff and jitter; tools run
  with timeouts; an overall deadline (`KP_AGENT_DEADLINE_SECONDS`, 120 s) turns into an
  abstention; a provider that stays down is the API's 503, as before.
- **No LangGraph checkpointer.** One graph run is one chat turn; conversation continuity comes
  from the stored messages, which the service already keeps for the conversation view. A
  checkpointer would store the same history twice, plus evidence, with its own retention
  problem. Revisit when a turn must pause and resume (e.g. a reviewer approving an answer).
- **`KP_CHAT_ENGINE`** selects `agent` (default) or `chain`; the evaluation runner has an
  `agent` mode that also scores intent accuracy and records each case's workflow.

## Measurements (2026-12-17, Gemma 4 12B, judge `judge_v1`)

| split | engine | behaviour | judged facts | unsupported claims | intent |
|---|---|---|---|---|---|
| dev | agent | 1.000 | 1.000 | 7.8% | 0.976 |
| dev | chain | 1.000 | 0.975 | 6.3% | |
| validation | agent | 0.806 | 0.909 | 3.4% | 1.000 |
| validation | chain | 0.806 | 0.909 | 5.7% | |
| adversarial | both | 0.625 | | 0% | 0.857 |

The agent is not worse on any split, so it is the default. Details: `trackers/phase_5.md`.

## Consequences
- Every answer carries its workflow (`understand:question → version:2025-2027 → search → ...`),
  stored with the message and shown in the UI.
- One extra model call per turn (about one second with Gemma 4 12B on the local GPU).
- A misclassified `out_of_scope` declines a question that the chain would have answered; the
  understanding prompt therefore prefers `question` when in doubt, and evaluation tracks
  intent accuracy per case.
- The number check rejects answers that compute new numbers (e.g. a percentage of a salary);
  such calculations belong in validated calculation tools (blueprint §11.4, a later phase).
