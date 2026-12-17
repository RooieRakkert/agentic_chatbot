"""Chat API contracts (blueprint §15.2-15.3, generalised for any domain).

The user's identity and role never appear here: they come from the auth context.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from knowledge_platform.contracts.documents import SectionRef

MAX_MESSAGE_LENGTH = 4000


class ResponseDetail(StrEnum):
    BRIEF = "brief"
    STANDARD = "standard"
    DETAILED = "detailed"


class ChatStatus(StrEnum):
    ANSWERED = "answered"
    NEEDS_CLARIFICATION = "needs_clarification"
    ABSTAINED = "abstained"
    ESCALATED = "escalated"  # handed to a human reviewer at the user's request


class Intent(StrEnum):
    """What the user wants; picks the agent's workflow (blueprint §11.2)."""

    QUESTION = "question"  # a question answered from the documents
    SECTION_LOOKUP = "section_lookup"  # "show me article 6.14"
    COMPARISON = "comparison"  # compare two cited sections
    HANDOFF = "handoff"  # the user asks for a human reviewer
    OUT_OF_SCOPE = "out_of_scope"  # outside the domain, or not a question at all
    CALCULATION = "calculation"  # an amount to compute, or values to look up in a table


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain_id: str
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    conversation_id: UUID | None = None
    question_date: date | None = Field(
        default=None, description="Date the question is about; selects the document version."
    )
    response_detail: ResponseDetail = ResponseDetail.STANDARD


class Citation(BaseModel):
    """A citation copied from verified Evidence, never generated free-form."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: UUID
    document_version_id: UUID | None = None  # None in answers stored before 2026-12-17
    section_id: UUID | None = Field(default=None, description="For GET /api/v1/sections/{id}.")
    document_title: str
    version_label: str
    section_path: list[SectionRef]
    page_start: int | None = None
    source_url: HttpUrl
    supporting_text: str


class EvidenceView(BaseModel):
    """A passage shown to the model, with its retrieval score: for curators checking answers."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(description="E1, E2, ... as in the prompt.")
    section_path: list[SectionRef]
    score: float
    text: str


class SectionView(BaseModel):
    """A whole section with its subsections, as stored."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    document_title: str
    version_label: str
    section_path: list[SectionRef]
    text: str
    page_start: int | None = None
    source_url: HttpUrl


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    message_id: UUID = Field(description="The stored answer; send it with feedback.")
    request_id: UUID
    status: ChatStatus
    answer: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    clarification_question: str | None = None
    abstention_reason: str | None = None
    trace_id: str | None = None
    intent: Intent | None = None
    version_label: str | None = Field(
        default=None, description="Document version the answer is based on."
    )
    effective_date: date | None = Field(
        default=None, description="Date the version was resolved for."
    )
    workflow: list[str] = Field(
        default_factory=list, description="Steps the assistant took, for traceability."
    )
    evidence: list[EvidenceView] = Field(
        default_factory=list, description="Passages the answer was based on (curators only)."
    )


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=2000)


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    status: ChatStatus | None = None
    citations: list[Citation] = Field(default_factory=list)


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    domain_id: str
    messages: list[ConversationMessage]


class IndexedVersion(BaseModel):
    """A document version the chat can answer from, for the UI's version banner."""

    model_config = ConfigDict(extra="forbid")

    document_title: str
    version_label: str
    valid_from: date
    valid_until: date | None = None
    source_url: HttpUrl


class DomainInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    language: str
    description: str
    disclaimer: str
    versions: list[IndexedVersion]
