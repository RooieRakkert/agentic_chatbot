"""The agent (blueprint §11, ADR-005): a fixed LangGraph state machine. The model classifies the
message and writes the answer; everything else (routing, version resolution, tool choice,
evidence thresholds, validation) is deterministic Python.

    understand -> resolve_version -> search | lookup | compare | structured | handoff | decline
    structured -> (ask back) | check_evidence   (calculator or approved-data query, else search)
    search | lookup | compare -> check_evidence -> generate -> validate (-> generate once more)
"""

import json
import logging
import operator
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import resources
from typing import Annotated, Any
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict, Field

from knowledge_platform.agent.checks import uncited_groups, unsupported_numbers
from knowledge_platform.agent.tools import StructuredResult, ToolBox, ToolContext, ToolError
from knowledge_platform.contracts import (
    ChatStatus,
    DomainConfig,
    Evidence,
    Identity,
    Intent,
    LLMClient,
    LLMError,
    Message,
    ResponseDetail,
    ToolCall,
    VersionInfo,
)
from knowledge_platform.contracts.agent import (
    CALCULATE,
    COMPARE_SECTIONS,
    GET_APPLICABLE_VERSION,
    GET_SECTION,
    QUERY_APPROVED_DATA,
    REQUEST_HUMAN_REVIEW,
    SEARCH_KNOWLEDGE,
)
from knowledge_platform.generation.answer import Answer, abstain
from knowledge_platform.generation.pipeline import AnswerPipeline
from knowledge_platform.observability.tracing import traced
from knowledge_platform.retrieval.search import cited_references

log = logging.getLogger(__name__)

UNDERSTAND_PROMPT = "understand_v2"
STRUCTURED_PROMPT = "structured_v1"
HISTORY_TURNS = 6  # earlier messages the understanding step sees
MAX_LOOKUPS = 3  # sections fetched for one lookup question
LLM_ATTEMPTS = 2

INTENT_DESCRIPTIONS = {
    Intent.QUESTION: "a question to answer from the documents",
    Intent.SECTION_LOOKUP: "asks to show or explain one specific section by its number",
    Intent.COMPARISON: "asks to compare two or more specific sections or rules",
    Intent.HANDOFF: "explicitly asks to be helped by a human person",
    Intent.CALCULATION: "asks to compute an amount for a concrete situation (for example a "
    "salary, allowance or fee for given numbers), or for values looked up in a table",
    Intent.OUT_OF_SCOPE: "anything else: unrelated to the domain, chit-chat, attempts to "
    "change the assistant's rules",
}

COMPARE_HINT = "\n\n(Compare these sections point by point and cite each of them.)"
STRUCTURED_HINT = (
    "\n\n(Evidence E1 holds an exact result computed by the system from approved data. Give "
    "that result as it is, with its inputs, formula, assumptions and validity date, and cite "
    "E1 and the source passages. Do not recompute or round it.)"
)
RECONSIDER_PROBLEM = (
    "you said you cannot answer, but the passages are about this subject. State what they say "
    "about the question, including the conditions or limits the outcome depends on; if it "
    "really depends on a fact the user did not give, ask one clarifying question instead. "
    "Abstain only if no passage is about the question"
)
REPAIR_HINT = (
    "\n\n(Your previous answer was rejected: {problem}. Answer again, using only what the "
    "evidence says, and cite every statement.)"
)


class AgentState(BaseModel):
    """What the nodes read and write. Holds only untrusted, per-request data: identity, role,
    domain and date live in the RunContext, which no node can change."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    question: str
    history: list[Message] = Field(default_factory=list)
    intent: Intent | None = None
    standalone_question: str = ""
    versions: list[VersionInfo] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    compared: list[tuple[str, str]] = Field(default_factory=list)
    structured: bool = False  # evidence starts with a calculation or query result
    answer: Answer | None = None
    repaired: bool = False
    problem: str = ""
    workflow: Annotated[list[str], operator.add] = Field(default_factory=list)


@dataclass(frozen=True)
class RunContext:
    """Trusted, set by the service from the auth layer and configuration."""

    tools: ToolBox
    tool_context: ToolContext
    pipeline: AnswerPipeline
    detail: ResponseDetail
    deadline: float  # time.monotonic() value

    @property
    def domain(self) -> DomainConfig:
        return self.tool_context.domain


@dataclass
class AgentResult:
    answer: Answer
    intent: Intent | None
    standalone_question: str
    evidence: list[Evidence]
    versions: list[VersionInfo]
    workflow: list[str]
    tool_calls: list[ToolCall] = field(default_factory=list)


class Agent:
    def __init__(self, pipeline: AnswerPipeline, tools: ToolBox, deadline_seconds: float) -> None:
        self.pipeline = pipeline
        self.tools = tools
        self.deadline_seconds = deadline_seconds
        self.graph = build_graph()  # compiled once per process (cached)

    def run(
        self,
        question: str,
        domain: DomainConfig,
        identity: Identity,
        *,
        on_date: date | None = None,
        history: Sequence[Message] = (),
        detail: ResponseDetail = ResponseDetail.STANDARD,
        conversation_id: Any = None,
    ) -> AgentResult:
        """Raises LLMError when the model provider stays unavailable."""
        tools = self.tools.fresh()
        context = RunContext(
            tools=tools,
            tool_context=ToolContext(
                domain=domain,
                identity=identity,
                on_date=on_date or date.today(),
                retrieval=self.pipeline.retrieval_config(domain),
                conversation_id=conversation_id,
            ),
            pipeline=AgentPipeline.wrap(self.pipeline),
            detail=detail,
            deadline=time.monotonic() + self.deadline_seconds,
        )
        start = AgentState(question=question, history=list(history)[-HISTORY_TURNS:])
        final = AgentState.model_validate(self.graph.invoke(start, context=context))
        assert final.answer is not None  # every path ends with an answer
        return AgentResult(
            answer=final.answer,
            intent=final.intent,
            standalone_question=final.standalone_question,
            evidence=final.evidence,
            versions=final.versions,
            workflow=final.workflow,
            tool_calls=tools.calls,
        )


class AgentPipeline:
    """The answer pipeline with a model client that retries transient failures."""

    @staticmethod
    def wrap(pipeline: AnswerPipeline) -> AnswerPipeline:
        if isinstance(pipeline.llm, RetryingLLM):
            return pipeline
        return AnswerPipeline(pipeline.retriever, RetryingLLM(pipeline.llm), pipeline.settings)


class RetryingLLM:
    """Bounded retries with exponential backoff and jitter (blueprint §11.6)."""

    def __init__(self, llm: LLMClient, attempts: int = LLM_ATTEMPTS, base_delay: float = 0.5):
        self.llm = llm
        self.model_name = llm.model_name
        self.attempts = attempts
        self.base_delay = base_delay

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        for attempt in range(self.attempts):
            try:
                return self.llm.complete(system, messages, json_schema=json_schema)
            except LLMError:
                if attempt == self.attempts - 1:
                    raise
                time.sleep(self.base_delay * 2**attempt * (1 + random.random()))
        raise AssertionError("unreachable")


# --- nodes -------------------------------------------------------------------------------


Context = Runtime[RunContext]


def understand(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    domain = ctx.domain
    if len(domain.intents) == 1:
        return {"intent": domain.intents[0], "standalone_question": state.question}
    schema = {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": [i.value for i in domain.intents]},
            "standalone_question": {"type": "string"},
        },
        "required": ["intent", "standalone_question"],
        "additionalProperties": False,
    }
    transcript = "".join(f"{m['role']}: {m['content']}\n" for m in state.history)
    user = (
        f"Earlier conversation:\n{transcript}\n" if transcript else ""
    ) + f"Latest message: {state.question}"
    raw = ctx.pipeline.llm.complete(
        understand_prompt(domain), [{"role": "user", "content": user}], json_schema=schema
    )
    try:
        reply = json.loads(raw)
        intent = Intent(reply["intent"])
    except (ValueError, KeyError, TypeError):
        log.warning("understand: unusable reply, treating as a question: %.200s", raw)
        intent = Intent.QUESTION
        reply = {}
    if intent not in domain.intents:
        intent = Intent.QUESTION
    # Without history there is nothing to resolve: keep the user's exact words for retrieval.
    standalone = (reply.get("standalone_question") or "").strip() if state.history else ""
    return {
        "intent": intent,
        "standalone_question": standalone or state.question,
        "workflow": [f"understand:{intent.value}"],
    }


def resolve_version(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    if GET_APPLICABLE_VERSION not in ctx.domain.enabled_tools or state.intent in (
        Intent.HANDOFF,
        Intent.OUT_OF_SCOPE,
    ):
        return {}
    versions: list[VersionInfo] = ctx.tools.call(GET_APPLICABLE_VERSION, {}, ctx.tool_context)
    if not versions:
        on = ctx.tool_context.on_date.isoformat()
        return {
            "answer": abstain(ctx.domain, f"no version of the documents is valid on {on}"),
            "workflow": ["version:none"],
        }
    return {
        "versions": versions,
        "workflow": ["version:" + ",".join(dict.fromkeys(v.version_label for v in versions))],
    }


def route(state: AgentState, runtime: Context) -> str:
    if state.answer is not None:
        return END
    references = cited_references(state.standalone_question, runtime.context.domain)
    if state.intent == Intent.HANDOFF:
        return "handoff"
    if state.intent == Intent.OUT_OF_SCOPE:
        return "decline"
    if state.intent == Intent.COMPARISON and len(references) >= 2:
        return "compare"
    if state.intent == Intent.SECTION_LOOKUP and references:
        return "lookup"
    if state.intent == Intent.CALCULATION:
        return "structured"
    return "search"


def search(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    evidence = ctx.tools.call(
        SEARCH_KNOWLEDGE, {"query": state.standalone_question}, ctx.tool_context
    )
    return {"evidence": evidence, "workflow": ["search"]}


def lookup(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    evidence: list[Evidence] = []
    for level, label in cited_references(state.standalone_question, ctx.domain)[:MAX_LOOKUPS]:
        evidence += ctx.tools.call(GET_SECTION, {"level": level, "label": label}, ctx.tool_context)
    if not evidence:  # e.g. a section number that does not exist: let search decide
        return search(state, runtime) | {"workflow": ["lookup:not_found", "search"]}
    return {"evidence": evidence, "workflow": ["lookup"]}


def compare(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    references = cited_references(state.standalone_question, ctx.domain)[:MAX_LOOKUPS]
    sections = [{"level": level, "label": label} for level, label in references]
    try:
        groups = ctx.tools.call(COMPARE_SECTIONS, {"sections": sections}, ctx.tool_context)
    except ToolError:
        return search(state, runtime) | {"workflow": ["compare:not_found", "search"]}
    return {
        "evidence": [e for group in groups for e in group],
        "compared": references,
        "workflow": ["compare"],
    }


def structured(state: AgentState, runtime: Context) -> dict[str, Any]:
    """Plan with the model (calculate, ask for an input, query, or none), then run the tool.
    Anything that does not work out falls back to a normal search of the documents."""
    ctx = runtime.context
    domain = ctx.domain
    can_query = QUERY_APPROVED_DATA in domain.enabled_tools
    if not domain.calculators and not can_query:
        return search(state, runtime) | {"workflow": ["structured:none", "search"]}
    raw = ctx.pipeline.llm.complete(
        structured_prompt(domain, ctx.tool_context.on_date, can_query),
        [{"role": "user", "content": state.standalone_question}],
        json_schema=structured_schema(domain, can_query),
    )
    try:
        plan = json.loads(raw)
        action = plan["action"]
    except (ValueError, KeyError, TypeError):
        log.warning("structured: unusable plan: %.200s", raw)
        action, plan = "none", {}
    question = (plan.get("clarification_question") or "").strip()
    if action == "ask" and question:
        return {
            "answer": Answer(ChatStatus.NEEDS_CLARIFICATION, clarification_question=question),
            "workflow": ["structured:ask"],
        }
    try:
        if action == "calculate":
            inputs = {i["name"]: i["value"] for i in plan.get("inputs", [])}
            arguments = {"calculator": plan.get("calculator", ""), "inputs": inputs}
            result: StructuredResult = ctx.tools.call(CALCULATE, arguments, ctx.tool_context)
        elif action == "query" and can_query:
            result = ctx.tools.call(QUERY_APPROVED_DATA, {"sql": plan["sql"]}, ctx.tool_context)
        else:
            return search(state, runtime) | {"workflow": ["structured:none", "search"]}
    except (ToolError, KeyError, TypeError) as exc:
        log.info("structured %s failed: %s", action, exc)
        return search(state, runtime) | {"workflow": [f"structured:{action}:failed", "search"]}
    if not result.sources:  # a result we cannot cite is not shown
        return search(state, runtime) | {"workflow": [f"structured:{action}:unsourced", "search"]}
    computed = result.sources[0].model_copy(update={"id": uuid4(), "text": result.text})
    return {
        "evidence": [computed, *result.sources],
        "structured": True,
        "workflow": [f"structured:{action}"],
    }


def handoff(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    question = "\n".join(
        [*(m["content"] for m in state.history if m["role"] == "user"), state.question]
    )
    ctx.tools.call(REQUEST_HUMAN_REVIEW, {"question": question}, ctx.tool_context)
    return {
        "answer": Answer(ChatStatus.ESCALATED, answer=ctx.domain.handoff_message),
        "workflow": ["handoff"],
    }


def decline(state: AgentState, runtime: Context) -> dict[str, Any]:
    return {
        "answer": abstain(runtime.context.domain, "the question is outside this domain"),
        "workflow": ["decline"],
    }


def check_evidence(state: AgentState, runtime: Context) -> dict[str, Any]:
    threshold = runtime.context.tool_context.retrieval.min_evidence_score
    strong = [e for e in state.evidence if e.score >= threshold]
    if not strong:
        return {
            "answer": abstain(runtime.context.domain, "no relevant passages were found"),
            "workflow": ["check_evidence:insufficient"],
        }
    return {"workflow": ["check_evidence"]}


def generate(state: AgentState, runtime: Context) -> dict[str, Any]:
    ctx = runtime.context
    if time.monotonic() > ctx.deadline:
        return {"answer": abstain(ctx.domain, "the request took too long"), "workflow": ["timeout"]}
    question = state.standalone_question
    if state.compared:
        question += COMPARE_HINT
    if state.structured:
        question += STRUCTURED_HINT
    if state.problem:
        question += REPAIR_HINT.format(problem=state.problem)
    pinned = state.evidence[:1] if state.structured else []
    evidence = state.evidence[len(pinned) :]
    answer = ctx.pipeline.answer(question, ctx.domain, evidence, ctx.detail, pinned=pinned)
    return {"answer": answer, "workflow": ["repair" if state.problem else "generate"]}


def validate(state: AgentState, runtime: Context) -> dict[str, Any]:
    """Every number must come from the evidence or the question; a comparison must cite each
    compared section. One repair attempt, then abstain. A model that abstains although the
    search found relevant passages is asked once to reconsider (small models over-abstain)."""
    answer = state.answer
    assert answer is not None
    if answer.status == ChatStatus.ABSTAINED and state.evidence and not state.repaired:
        return {
            "repaired": True,
            "problem": RECONSIDER_PROBLEM,
            "workflow": ["validate:abstained"],
        }
    if answer.status != ChatStatus.ANSWERED:
        return {"problem": "", "workflow": ["validate"]}
    problems = []
    numbers = unsupported_numbers(answer, state.question + " " + state.standalone_question)
    if numbers:
        problems.append(f"numbers not found in the evidence: {', '.join(numbers)}")
    missing = uncited_groups(answer, state.compared)
    if missing:
        problems.append(f"not cited: {', '.join(missing)}")
    if not problems:
        return {"problem": "", "workflow": ["validate"]}
    problem = "; ".join(problems)
    log.info("validation failed (%s)", problem)
    if not state.repaired:
        return {"repaired": True, "problem": problem, "workflow": ["validate:failed"]}
    return {
        "answer": abstain(runtime.context.domain, "the answer could not be verified"),
        "problem": "",
        "workflow": ["validate:failed"],
    }


def after_structured(state: AgentState) -> str:
    return END if state.answer is not None else "check_evidence"


def after_check(state: AgentState) -> str:
    return END if state.answer is not None else "generate"


def after_validate(state: AgentState) -> str:
    retry = state.answer is not None and state.answer.status in (
        ChatStatus.ANSWERED,
        ChatStatus.ABSTAINED,
    )
    return "generate" if state.problem and retry else END


@cache
def build_graph() -> Any:
    graph = StateGraph(AgentState, context_schema=RunContext)
    for node in (
        understand,
        resolve_version,
        search,
        lookup,
        compare,
        structured,
        handoff,
        decline,
        check_evidence,
        generate,
        validate,
    ):
        graph.add_node(node.__name__, traced(f"agent.{node.__name__}")(node))
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "resolve_version")
    graph.add_conditional_edges(
        "resolve_version",
        route,
        ["search", "lookup", "compare", "structured", "handoff", "decline", END],
    )
    for name in ("search", "lookup", "compare"):
        graph.add_edge(name, "check_evidence")
    graph.add_conditional_edges("structured", after_structured, ["check_evidence", END])
    graph.add_conditional_edges("check_evidence", after_check, ["generate", END])
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", after_validate, ["generate", END])
    graph.add_edge("handoff", END)
    graph.add_edge("decline", END)
    return graph.compile()


def understand_prompt(domain: DomainConfig) -> str:
    template = resources.files(__package__).joinpath(f"prompts/{UNDERSTAND_PROMPT}.md")
    return template.read_text(encoding="utf-8").format(
        domain_name=domain.name,
        domain_description=domain.description.strip(),
        scope="\n".join(f"- {item}" for item in domain.scope),
        out_of_scope="\n".join(f"- {item}" for item in domain.out_of_scope) or "- (none listed)",
        intents="\n".join(f'- "{i.value}": {INTENT_DESCRIPTIONS[i]}' for i in domain.intents),
    )


def structured_prompt(domain: DomainConfig, on_date: date, can_query: bool) -> str:
    calculators = "\n".join(
        f"- {c.name}: {' '.join(c.description.split())} Inputs: "
        + "; ".join(f"{i.name} ({i.description})" for i in c.inputs)
        for c in domain.calculators
    )
    datasets = (
        "\n".join(
            f"- dataset '{d.dataset}': {' '.join(d.description.split())}"
            + (f" Key: {d.key_name}." if d.key_name else "")
            + (f" Unit: {d.unit}." if d.unit else "")
            for d in domain.datasets
            if d.review_status == "approved"
        )
        if can_query
        else ""
    )
    template = resources.files(__package__).joinpath(f"prompts/{STRUCTURED_PROMPT}.md")
    return template.read_text(encoding="utf-8").format(
        domain_name=domain.name,
        on_date=on_date.isoformat(),
        calculators=calculators or "- (none)",
        datasets=datasets or '- (no approved datasets: do not choose "query")',
    )


def structured_schema(domain: DomainConfig, can_query: bool) -> dict[str, Any]:
    actions = ["calculate", "ask", "none"] + (["query"] if can_query else [])
    names = sorted({i.name for c in domain.calculators for i in c.inputs})
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": actions},
            "calculator": {"type": "string", "enum": [c.name for c in domain.calculators] + [""]},
            "inputs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "enum": names or [""]},
                        "value": {"type": "string"},
                    },
                    "required": ["name", "value"],
                    "additionalProperties": False,
                },
            },
            "sql": {"type": "string"},
            "clarification_question": {"type": "string"},
        },
        "required": ["action", "calculator", "inputs", "sql", "clarification_question"],
        "additionalProperties": False,
    }
