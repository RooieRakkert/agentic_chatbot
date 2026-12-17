"""Answer generation with a scripted LLM: citations are checked server-side."""

import uuid
from pathlib import Path

import pytest

from knowledge_platform.contracts import (
    ChatStatus,
    DomainConfig,
    Evidence,
    LLMError,
    ResponseDetail,
    SectionRef,
)
from knowledge_platform.domains import load_domain
from knowledge_platform.generation.answer import generate_answer, system_prompt
from knowledge_platform.generation.context import EvidencePackage, build_package
from tests.fakes import ScriptedLLM, abstained, answered


@pytest.fixture
def domain(domains_dir: Path) -> DomainConfig:
    return load_domain(domains_dir / "_fixture")


def evidence(label: str, text: str, score: float = 0.9) -> Evidence:
    return Evidence(
        chunk_id=uuid.uuid4(),
        section_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        document_title="Handbook",
        version_label="2025",
        section_path=[SectionRef(level="rule", display_name="Rule", label=label, title="Watering")],
        text=f"Rule {label} \u203a Watering\n{text}",
        page_start=None,
        source_url="https://example.org/handbook",
        score=score,
    )


@pytest.fixture
def package() -> EvidencePackage:
    return build_package(
        [evidence("B2", "Watering before 09:00 only."), evidence("B1", "Open 07:00-21:00.")],
        max_tokens=1000,
    )


def test_valid_answer_gets_citations_from_the_evidence(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    llm = ScriptedLLM(lambda s, u: answered("Before 09:00 [E1].", ["E1"]))

    result = generate_answer("When may I water?", domain, package, llm)

    assert result.status == ChatStatus.ANSWERED
    assert result.answer == "Before 09:00 [1]."
    [citation] = result.citations
    source = package.items["E1"]
    assert citation.evidence_id == source.id
    assert citation.section_path == source.section_path
    assert citation.supporting_text == "Watering before 09:00 only."  # path line dropped


def test_inline_citations_count_even_if_not_listed(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    llm = ScriptedLLM(lambda s, u: answered("Open at 07:00 [E2], water before 09:00 [E1].", ["E2"]))

    result = generate_answer("q", domain, package, llm)

    assert [c.evidence_id for c in result.citations] == [
        package.items["E2"].id,
        package.items["E1"].id,
    ]
    assert result.answer == "Open at 07:00 [1], water before 09:00 [2]."


def test_loose_citation_brackets_are_normalised(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    reply = answered("Before 09:00 [E1, Rule B2], from 07:00 [E2, E1].", [])

    result = generate_answer("q", domain, package, ScriptedLLM(lambda s, u: reply))

    assert result.status == ChatStatus.ANSWERED
    assert result.answer == "Before 09:00 [1], from 07:00 [2][1]."


@pytest.mark.parametrize(
    "reply",
    [
        answered("Before 09:00 [E7].", ["E7"]),  # invented label
        answered("Before 09:00 [E1].", ["E1", "E9"]),  # one invented label is enough
        answered("Before 09:00.", []),  # no citation at all
        answered("", ["E1"]),  # no answer text
    ],
)
def test_unverifiable_answers_become_abstentions(
    domain: DomainConfig, package: EvidencePackage, reply: dict[str, object]
) -> None:
    result = generate_answer("q", domain, package, ScriptedLLM(lambda s, u: reply))

    assert result.status == ChatStatus.ABSTAINED
    assert result.answer == domain.abstention_message
    assert result.citations == []


def test_no_evidence_abstains_without_calling_the_llm(domain: DomainConfig) -> None:
    llm = ScriptedLLM()

    result = generate_answer("q", domain, EvidencePackage({}), llm)

    assert result.status == ChatStatus.ABSTAINED
    assert llm.calls == []


def test_model_abstention_uses_the_domain_message(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    result = generate_answer(
        "q", domain, package, ScriptedLLM(lambda s, u: abstained("out of scope"))
    )

    assert result.status == ChatStatus.ABSTAINED
    assert result.answer == domain.abstention_message
    assert result.abstention_reason == "out of scope"


def test_clarification_question_is_passed_on(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    reply = {**abstained(""), "status": "needs_clarification", "clarification_question": "Which?"}

    result = generate_answer("q", domain, package, ScriptedLLM(lambda s, u: reply))

    assert result.status == ChatStatus.NEEDS_CLARIFICATION
    assert result.clarification_question == "Which?"


def test_malformed_model_output_is_an_llm_error(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    llm = ScriptedLLM(lambda s, u: {"status": "maybe"})

    with pytest.raises(LLMError):
        generate_answer("q", domain, package, llm)


def test_prompt_carries_domain_fragments_and_evidence(
    domain: DomainConfig, package: EvidencePackage
) -> None:
    llm = ScriptedLLM(lambda s, u: answered("x [E1]", ["E1"]))

    generate_answer("When may I water?", domain, package, llm, persona="You are a gardener.")

    [(system, user)] = llm.calls
    assert domain.name in system
    assert "You are a gardener." in system
    assert domain.scope[0] in system
    assert "'en'" in system
    assert "{" not in system.split("Return JSON")[0]  # every placeholder filled
    assert "[E1] Handbook (2025): Rule B2" in user
    assert user.endswith("Question: When may I water?")


def test_detail_level_changes_the_instruction(domain: DomainConfig) -> None:
    brief = system_prompt(domain, "", ResponseDetail.BRIEF)
    detailed = system_prompt(domain, "", ResponseDetail.DETAILED)
    assert brief != detailed


def test_package_dedupes_and_respects_the_budget() -> None:
    same = evidence("B2", "Same text.")
    duplicate = same.model_copy(update={"id": uuid.uuid4()})
    long = evidence("C1", "word " * 400)

    package = build_package([same, duplicate, long, evidence("B1", "Short.")], max_tokens=50)

    assert [e.section_path[0].label for e in package.items.values()] == ["B2", "B1"]
    assert list(package.items) == ["E1", "E2"]
