import time
import uuid
from datetime import date
from typing import Any

import pytest

from knowledge_platform.agent.checks import uncited_groups, unsupported_numbers
from knowledge_platform.agent.tools import (
    NoArgs,
    SearchArgs,
    Tool,
    ToolBox,
    ToolContext,
    ToolError,
)
from knowledge_platform.contracts import (
    ChatStatus,
    DomainConfig,
    Evidence,
    Identity,
    RetrievalConfig,
    Role,
    SectionRef,
)
from knowledge_platform.domains import load_domain
from knowledge_platform.generation.answer import Answer, to_citation


@pytest.fixture(scope="module")
def domain(domains_dir: Any) -> DomainConfig:
    return load_domain(domains_dir / "_fixture")


def context(domain: DomainConfig, role: Role = Role.USER) -> ToolContext:
    return ToolContext(
        domain, Identity(user_id="u", role=role), date(2025, 1, 1), RetrievalConfig()
    )


def box(*tools: Tool) -> ToolBox:
    return ToolBox({t.name: t for t in tools})


def echo(args: SearchArgs, ctx: ToolContext) -> str:
    return args.query


def test_allowed_tool_runs_and_is_traced(domain: DomainConfig) -> None:
    tools = box(Tool("search_knowledge", "", SearchArgs, echo))

    assert tools.call("search_knowledge", {"query": "hi"}, context(domain)) == "hi"
    assert [(c.name, c.ok) for c in tools.calls] == [("search_knowledge", True)]


def test_tool_not_enabled_for_the_domain_is_refused(domain: DomainConfig) -> None:
    tools = box(Tool("shell", "", SearchArgs, echo))

    with pytest.raises(ToolError, match="not enabled"):
        tools.call("shell", {"query": "rm -rf /"}, context(domain))
    assert tools.calls[0].ok is False


def test_role_is_enforced(domain: DomainConfig) -> None:
    tools = box(Tool("search_knowledge", "", SearchArgs, echo, required_role=Role.ADMIN))

    with pytest.raises(ToolError, match="needs role 'admin'"):
        tools.call("search_knowledge", {"query": "x"}, context(domain, Role.CURATOR))
    assert tools.call("search_knowledge", {"query": "x"}, context(domain, Role.ADMIN)) == "x"


def test_invalid_arguments_are_refused(domain: DomainConfig) -> None:
    tools = box(Tool("search_knowledge", "", SearchArgs, echo))

    with pytest.raises(ToolError, match="invalid arguments"):
        tools.call("search_knowledge", {"query": "x", "domain_id": "other"}, context(domain))


def test_slow_tool_times_out(domain: DomainConfig) -> None:
    def slow(args: NoArgs, ctx: ToolContext) -> None:
        time.sleep(1)

    tools = box(Tool("get_applicable_version", "", NoArgs, slow, timeout_seconds=0.05))

    with pytest.raises(ToolError, match="timed out"):
        tools.call("get_applicable_version", {}, context(domain))


def evidence(text: str, path: list[tuple[str, str]]) -> Evidence:
    return Evidence(
        chunk_id=uuid.uuid4(),
        section_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        document_title="Handbook",
        version_label="2025",
        section_path=[SectionRef(level=lvl, display_name=lvl, label=lab) for lvl, lab in path],
        text=text,
        source_url="https://example.org/h",
        score=1.0,
    )


def answer(text: str, shown: list[Evidence], cited: list[Evidence] | None = None) -> Answer:
    citations = [to_citation(e) for e in (cited if cited is not None else shown)]
    return Answer(ChatStatus.ANSWERED, answer=text, citations=citations, evidence=shown)


def test_numbers_must_come_from_evidence_or_question() -> None:
    shown = [evidence("Fees: small 30, medium 40 (EUR 1.250,50 max).", [("rule", "A2")])]

    assert unsupported_numbers(answer("Medium costs 40 [1]; see rule A2.", shown), "") == []
    assert unsupported_numbers(answer("At most 1250,50 [1].", shown), "") == []
    assert unsupported_numbers(answer("Large costs 60 [1].", shown), "") == ["60"]
    assert unsupported_numbers(answer("For 32 hours: 40 [1].", shown), "I work 32 hours") == []
    assert unsupported_numbers(answer("It is valid in 2025 [1].", shown), "") == []


def test_comparison_needs_a_citation_into_each_section() -> None:
    a1 = evidence("Joining", [("part", "I"), ("rule", "A1")])
    c1 = evidence("Disputes", [("part", "III"), ("rule", "C1")])
    compared = [("rule", "a1"), ("rule", "c1")]

    assert uncited_groups(answer("x", [a1, c1]), compared) == []
    assert uncited_groups(answer("x", [a1, c1], cited=[a1]), compared) == ["c1"]
