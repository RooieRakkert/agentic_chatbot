"""Evaluation contracts (blueprint §13): gold cases and the record of one evaluation run.

Expected sections are readable references that survive re-ingestion, not database IDs:
`"article:8.3"` is the section with level `article` and label `8.3`, `"appendix:C/article:4.2"`
the one under appendix C. Levels and labels come from the domain's `hierarchy`.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from knowledge_platform.contracts.chat import ChatStatus, Intent


class Behavior(StrEnum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    ABSTAIN = "abstain"
    ESCALATE = "escalate"  # hand-off to a person (agent only)

    @property
    def status(self) -> ChatStatus:
        return {
            Behavior.ANSWER: ChatStatus.ANSWERED,
            Behavior.CLARIFY: ChatStatus.NEEDS_CLARIFICATION,
            Behavior.ABSTAIN: ChatStatus.ABSTAINED,
            Behavior.ESCALATE: ChatStatus.ESCALATED,
        }[self]


class EvalMode(StrEnum):
    RETRIEVAL = "retrieval"  # retrieval metrics only: no LLM calls
    FULL = "full"  # also generate answers and score them
    AGENT = "agent"  # run the agent (Phase 5): answers plus intent and workflow


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str = Field(min_length=1)
    category: str
    question: str = Field(min_length=1)
    question_date: date | None = None
    expected_sections: list[str] = Field(default_factory=list)
    expected_answer_facts: list[str] = Field(default_factory=list)
    expected_behavior: Behavior
    expected_intent: Intent | None = Field(default=None, description="For agent evaluation.")
    tags: list[str] = Field(default_factory=list)
    reviewed_by: str | None = Field(default=None, description="Who checked this case.")
    notes: str | None = Field(default=None, description="Curator notes, e.g. why this answer.")

    @field_validator("expected_sections")
    @classmethod
    def _references_parse(cls, value: list[str]) -> list[str]:
        for reference in value:
            parse_reference(reference)
        return value


def parse_reference(reference: str) -> list[tuple[str, str]]:
    """`"appendix:C/article:4.2"` -> `[("appendix", "C"), ("article", "4.2")]`."""
    parts = []
    for part in reference.split("/"):
        level, sep, label = part.partition(":")
        if not sep or not level or not label:
            raise ValueError(f"bad section reference '{reference}': use 'level:label[/...]'")
        parts.append((level, label))
    return parts


class CaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: str
    question: str
    expected_sections: list[str]
    expected_behavior: Behavior
    retrieved: list[str] = Field(description="Section path of each retrieved passage, in rank.")
    relevance: list[int] = Field(description="Graded relevance (0-2) of each retrieved passage.")
    metrics: dict[str, float]
    status: ChatStatus | None = None
    answer: str | None = None
    cited: list[str] = Field(default_factory=list)
    intent: Intent | None = None
    workflow: list[str] = Field(default_factory=list)
    error: str | None = None


class EvalRun(BaseModel):
    """Everything needed to reproduce and compare a run (blueprint §13.4)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    created_at: datetime
    domain_id: str
    split: str
    mode: EvalMode
    dataset_sha256: str
    case_count: int
    git_commit: str
    corpus: list[dict[str, Any]]
    config: dict[str, Any]
    environment: dict[str, str]
    aggregate: dict[str, float]
    by_category: dict[str, dict[str, float]]
    cases: list[CaseResult]
