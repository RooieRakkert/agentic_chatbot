"""The agent's tools (blueprint §11.4): read-only lookups plus one hand-off, each with a typed
input, a minimum role and a timeout. The agent reaches data only through `ToolBox.call`, which
enforces the domain's allowlist and the caller's role on every call."""

import contextvars
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import (
    DomainConfig,
    Evidence,
    Identity,
    RetrievalConfig,
    Retriever,
    Role,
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
from knowledge_platform.contracts.structured import Calculation
from knowledge_platform.db import models
from knowledge_platform.observability.tracing import span
from knowledge_platform.structured.calculators import CalculationError, Calculators
from knowledge_platform.structured.text2sql import ApprovedData, QueryRejected, QueryResult

ROLE_RANK = {Role.USER: 0, Role.CURATOR: 1, Role.ADMIN: 2}

# Runs tools so a stuck one can be abandoned at its timeout (the thread itself finishes later).
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tool")


class ToolError(Exception):
    """A tool was refused, got bad arguments, failed or timed out."""


@dataclass(frozen=True)
class ToolContext:
    """Trusted request facts, set by the service; never taken from the model or the message."""

    domain: DomainConfig
    identity: Identity
    on_date: date
    retrieval: RetrievalConfig
    conversation_id: UUID | None = None


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SearchArgs(Args):
    query: str = Field(min_length=1, max_length=4000)


class SectionArgs(Args):
    level: str
    label: str


class CompareArgs(Args):
    sections: list[SectionArgs] = Field(min_length=2, max_length=4)


class ReviewArgs(Args):
    question: str = Field(min_length=1, max_length=4000)


class NoArgs(Args):
    pass


class CalculateArgs(Args):
    calculator: str = Field(max_length=64)
    inputs: dict[str, str | int | float] = Field(max_length=10)


class QueryArgs(Args):
    sql: str = Field(min_length=1, max_length=2000)


@dataclass(frozen=True)
class StructuredResult:
    """A calculation or query result, as text for the model, with its source passages."""

    text: str
    sources: list[Evidence]
    calculation: Calculation | None = None
    query: QueryResult | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[Args]
    run: Callable[[Any, ToolContext], Any]
    required_role: Role = Role.USER
    timeout_seconds: float = 30.0


@dataclass
class ToolBox:
    tools: dict[str, Tool]
    calls: list[ToolCall] = field(default_factory=list)

    def call(self, name: str, arguments: dict[str, Any], context: ToolContext) -> Any:
        """Run one tool. Raises ToolError when it is not allowed here, the arguments are
        invalid, it fails or it exceeds its timeout. Every attempt is recorded in `calls`."""
        started = time.perf_counter()
        with span(f"tool.{name}") as current:
            result = self._call(name, arguments, context, started)
            current.set_attribute("tool.ok", self.calls[-1].ok)
            return result

    def _call(
        self, name: str, arguments: dict[str, Any], context: ToolContext, started: float
    ) -> Any:
        try:
            tool = self._allowed(name, context)
            args = tool.args.model_validate(arguments)
            # copy_context: the tool thread stays inside the caller's trace
            future = _POOL.submit(contextvars.copy_context().run, tool.run, args, context)
            result = future.result(timeout=tool.timeout_seconds)
        except FutureTimeout:
            return self._fail(name, started, "timed out")
        except ValidationError as exc:
            return self._fail(name, started, f"invalid arguments: {exc.error_count()} error(s)")
        except ToolError as exc:
            return self._fail(name, started, str(exc))
        self.calls.append(ToolCall(name=name, ok=True, ms=_ms(started)))
        return result

    def _allowed(self, name: str, context: ToolContext) -> Tool:
        if name not in context.domain.enabled_tools or name not in self.tools:
            raise ToolError(f"tool '{name}' is not enabled for this domain")
        tool = self.tools[name]
        if ROLE_RANK[context.identity.role] < ROLE_RANK[tool.required_role]:
            raise ToolError(f"tool '{name}' needs role '{tool.required_role}'")
        return tool

    def _fail(self, name: str, started: float, detail: str) -> Any:
        self.calls.append(ToolCall(name=name, ok=False, ms=_ms(started), detail=detail))
        raise ToolError(f"{name}: {detail}")

    def fresh(self) -> "ToolBox":
        """Same tools, empty trace: one per request."""
        return ToolBox(self.tools)


def default_tools(sessions: sessionmaker[Session], retriever: Retriever) -> ToolBox:
    def search(args: SearchArgs, ctx: ToolContext) -> list[Evidence]:
        return retriever.retrieve(args.query, ctx.domain, on_date=ctx.on_date, config=ctx.retrieval)

    def get_section(args: SectionArgs, ctx: ToolContext) -> list[Evidence]:
        return retriever.section(args.level, args.label, ctx.domain, on_date=ctx.on_date)

    def compare(args: CompareArgs, ctx: ToolContext) -> list[list[Evidence]]:
        found = [get_section(section, ctx) for section in args.sections]
        missing = [
            s.label for s, passages in zip(args.sections, found, strict=True) if not passages
        ]
        if missing:
            raise ToolError(f"section(s) not found: {', '.join(missing)}")
        return found

    def versions(_: NoArgs, ctx: ToolContext) -> list[VersionInfo]:
        return retriever.versions(ctx.domain, ctx.on_date)

    def review(args: ReviewArgs, ctx: ToolContext) -> UUID:
        # Minimal record: who, which conversation, the question. Nothing else is stored.
        with sessions.begin() as session:
            request = models.ReviewRequest(
                conversation_id=ctx.conversation_id,
                domain_id=ctx.domain.id,
                user_id=ctx.identity.user_id,
                question=args.question,
            )
            session.add(request)
            session.flush()
            return request.id

    calculators = Calculators(sessions)
    approved = ApprovedData(sessions)

    def sources(section_ids: list[UUID], ctx: ToolContext) -> list[Evidence]:
        unique = list(dict.fromkeys(section_ids))
        return retriever.sections_by_id(unique, ctx.domain, on_date=ctx.on_date)

    def calculate(args: CalculateArgs, ctx: ToolContext) -> StructuredResult:
        try:
            result = calculators.run(ctx.domain, args.calculator, args.inputs, ctx.on_date)
        except CalculationError as exc:
            raise ToolError(str(exc)) from None
        ids = [UUID(p.source_section_id) for p in result.parameters if p.source_section_id]
        return StructuredResult(result.explain(), sources(ids, ctx), calculation=result)

    def query(args: QueryArgs, ctx: ToolContext) -> StructuredResult:
        try:
            result = approved.query(args.sql, ctx.domain.id)
        except QueryRejected as exc:
            raise ToolError(str(exc)) from None
        ids = approved.source_sections(result.sql, ctx.domain.id, ctx.on_date)
        text = f"Rows from the approved data (query: {result.sql}):\n{result.as_text()}"
        return StructuredResult(text, sources(ids, ctx), query=result)

    short = 10.0
    tools = [
        Tool(SEARCH_KNOWLEDGE, "Hybrid search of the documents", SearchArgs, search),
        Tool(GET_SECTION, "One whole section", SectionArgs, get_section, timeout_seconds=short),
        Tool(COMPARE_SECTIONS, "Two or more sections", CompareArgs, compare, timeout_seconds=short),
        Tool(GET_APPLICABLE_VERSION, "Versions valid", NoArgs, versions, timeout_seconds=short),
        Tool(REQUEST_HUMAN_REVIEW, "Hand to a person", ReviewArgs, review, timeout_seconds=short),
        Tool(
            CALCULATE, "Run a declared calculator", CalculateArgs, calculate, timeout_seconds=short
        ),
        Tool(QUERY_APPROVED_DATA, "Guarded SELECT", QueryArgs, query, timeout_seconds=short),
    ]
    return ToolBox({tool.name: tool for tool in tools})


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)
