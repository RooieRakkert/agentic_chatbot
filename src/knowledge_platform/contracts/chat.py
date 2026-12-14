"""Chat API contracts (blueprint §15.2-15.3, generalised for any domain).

The user's identity and role never appear here: they come from the auth context.
"""

from datetime import date
from enum import StrEnum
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
    document_title: str
    section_path: list[SectionRef]
    page_start: int | None = None
    source_url: HttpUrl
    supporting_text: str


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    request_id: UUID
    status: ChatStatus
    answer: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    clarification_question: str | None = None
    abstention_reason: str | None = None
    trace_id: str | None = None
