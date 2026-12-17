"""One chat turn: retrieve -> build the evidence package -> generate -> validate -> store.

Transport-agnostic: the API wraps this, tests call it directly.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.agent import Agent, default_tools
from knowledge_platform.agent.graph import HISTORY_TURNS
from knowledge_platform.agent.tools import ROLE_RANK
from knowledge_platform.config import Settings
from knowledge_platform.contracts import (
    ChatRequest,
    ChatResponse,
    ChatStatus,
    Citation,
    Conversation,
    ConversationMessage,
    DomainConfig,
    DomainInfo,
    EvidenceView,
    FeedbackRequest,
    Identity,
    IndexedVersion,
    LLMClient,
    Message,
    Retriever,
    Role,
    SectionView,
)
from knowledge_platform.contracts.admin import IngestionRunView, ReviewRequestView
from knowledge_platform.db import models
from knowledge_platform.generation.answer import PROMPT_VERSION, Answer
from knowledge_platform.generation.pipeline import AnswerPipeline
from knowledge_platform.observability.metrics import (
    CHAT_LATENCY,
    CHAT_REQUESTS,
    CITATIONS,
    TOOL_CALLS,
)
from knowledge_platform.observability.tracing import current_trace_id

log = logging.getLogger(__name__)


class NotFoundError(Exception):
    """The domain, conversation or message does not exist, or is not the caller's."""


@dataclass
class ChatService:
    sessions: sessionmaker[Session]
    retriever: Retriever
    llm: LLMClient
    domains: dict[str, DomainConfig]
    settings: Settings

    def chat(self, request: ChatRequest, identity: Identity, request_id: uuid.UUID) -> ChatResponse:
        """Raises NotFoundError for an unknown domain or conversation, LLMError on outage."""
        domain = self._domain(request.domain_id)
        with self.sessions.begin() as session:
            conversation_id = self._conversation(session, request, identity)
            history = self._history(session, conversation_id)
            session.add(
                models.ChatMessage(
                    conversation_id=conversation_id, role="user", content=request.message
                )
            )
        response = ChatResponse(
            conversation_id=conversation_id,
            message_id=uuid.uuid4(),
            request_id=request_id,
            status=ChatStatus.ABSTAINED,
            effective_date=request.question_date or date.today(),
        )
        trace: dict[str, Any] = {}
        started = time.perf_counter()
        if self.settings.chat_engine == "agent":
            result = self._agent().run(
                request.message,
                domain,
                identity,
                on_date=response.effective_date,
                history=history,
                detail=request.response_detail,
                conversation_id=conversation_id,
            )
            answer = result.answer
            response.intent = result.intent
            response.workflow = result.workflow
            response.trace_id = current_trace_id()
            labels = dict.fromkeys(v.version_label for v in result.versions)
            response.version_label = ", ".join(labels) or None
            trace = {
                "trace_id": response.trace_id,
                "standalone_question": result.standalone_question,
                "tool_calls": [c.model_dump() for c in result.tool_calls],
            }
            for call in result.tool_calls:
                TOOL_CALLS.labels(domain.id, call.name, str(call.ok).lower()).inc()
        else:
            answer = self._chain_answer(request, domain)
        CHAT_LATENCY.labels(domain.id).observe(time.perf_counter() - started)
        intent = response.intent.value if response.intent else "none"
        CHAT_REQUESTS.labels(domain.id, answer.status.value, intent).inc()
        if answer.status == ChatStatus.ANSWERED:
            CITATIONS.labels(domain.id).observe(len(answer.citations))
        response.status = answer.status
        response.answer = answer.answer
        response.citations = answer.citations
        response.clarification_question = answer.clarification_question
        response.abstention_reason = answer.abstention_reason
        if ROLE_RANK[identity.role] >= ROLE_RANK[Role.CURATOR]:
            response.evidence = [
                EvidenceView(label=f"E{n}", section_path=e.section_path, score=e.score, text=e.text)
                for n, e in enumerate(answer.evidence, start=1)
            ]
        with self.sessions.begin() as session:
            session.add(
                models.ChatMessage(
                    id=response.message_id,
                    conversation_id=conversation_id,
                    role="assistant",
                    content=answer.answer or answer.clarification_question or "",
                    payload=response.model_dump(mode="json", exclude={"evidence"})
                    | trace
                    | {
                        "engine": self.settings.chat_engine,
                        "prompt_version": PROMPT_VERSION,
                        "llm_model": self.settings.llm_model,
                    },
                )
            )
        return response

    def _agent(self) -> Agent:
        pipeline = AnswerPipeline(self.retriever, self.llm, self.settings)
        tools = default_tools(self.sessions, self.retriever)
        return Agent(pipeline, tools, self.settings.agent_deadline_seconds)

    def _chain_answer(self, request: ChatRequest, domain: DomainConfig) -> Answer:
        pipeline = AnswerPipeline(self.retriever, self.llm, self.settings)
        evidence = pipeline.retrieve(request.message, domain, request.question_date)
        return pipeline.answer(request.message, domain, evidence, request.response_detail)

    def _history(self, session: Session, conversation_id: uuid.UUID) -> list[Message]:
        rows = session.scalars(
            select(models.ChatMessage)
            .where(models.ChatMessage.conversation_id == conversation_id)
            .order_by(models.ChatMessage.created_at.desc(), models.ChatMessage.role)
            .limit(HISTORY_TURNS)
        ).all()
        return [
            {"role": "assistant" if r.role == "assistant" else "user", "content": r.content}
            for r in reversed(rows)
        ]

    def section(self, domain_id: str, section_id: uuid.UUID) -> SectionView:
        found = self.retriever.section_view(section_id, self._domain(domain_id))
        if found is None:
            raise NotFoundError("section not found")
        return found

    def _domain(self, domain_id: str) -> DomainConfig:
        try:
            return self.domains[domain_id]
        except KeyError:
            raise NotFoundError(f"unknown domain '{domain_id}'") from None

    def _conversation(
        self, session: Session, request: ChatRequest, identity: Identity
    ) -> uuid.UUID:
        if request.conversation_id is None:
            conversation = models.Conversation(
                domain_id=request.domain_id, user_id=identity.user_id
            )
            session.add(conversation)
            session.flush()
            return conversation.id
        found = session.get(models.Conversation, request.conversation_id)
        if (
            found is None
            or found.user_id != identity.user_id
            or found.domain_id != request.domain_id
        ):
            raise NotFoundError("conversation not found")
        return found.id

    def conversation(self, conversation_id: uuid.UUID, identity: Identity) -> Conversation:
        with self.sessions() as session:
            found = session.get(models.Conversation, conversation_id)
            if found is None or found.user_id != identity.user_id:
                raise NotFoundError("conversation not found")
            rows = session.scalars(
                select(models.ChatMessage)
                .where(models.ChatMessage.conversation_id == conversation_id)
                .order_by(models.ChatMessage.created_at, models.ChatMessage.role.desc())
            ).all()
            return Conversation(
                id=found.id,
                domain_id=found.domain_id,
                messages=[_message(row) for row in rows],
            )

    def feedback(self, request: FeedbackRequest, identity: Identity) -> None:
        with self.sessions.begin() as session:
            owner = session.scalar(
                select(models.Conversation.user_id)
                .join(models.ChatMessage)
                .where(
                    models.ChatMessage.id == request.message_id,
                    models.ChatMessage.role == "assistant",
                )
            )
            if owner != identity.user_id:
                raise NotFoundError("message not found")
            session.add(
                models.Feedback(
                    message_id=request.message_id,
                    user_id=identity.user_id,
                    rating=request.rating,
                    comment=request.comment,
                )
            )

    def review_requests(self, status: str = "open") -> list[ReviewRequestView]:
        with self.sessions() as session:
            rows = session.scalars(
                select(models.ReviewRequest)
                .where(models.ReviewRequest.status == status)
                .order_by(models.ReviewRequest.created_at)
            ).all()
            return [ReviewRequestView.model_validate(r, from_attributes=True) for r in rows]

    def close_review_request(self, request_id: uuid.UUID) -> None:
        with self.sessions.begin() as session:
            found = session.get(models.ReviewRequest, request_id)
            if found is None:
                raise NotFoundError("review request not found")
            found.status = "closed"

    def ingestion_runs(self, limit: int = 50) -> list[IngestionRunView]:
        with self.sessions() as session:
            rows = session.scalars(
                select(models.IngestionRun)
                .order_by(models.IngestionRun.started_at.desc())
                .limit(limit)
            ).all()
            return [IngestionRunView.model_validate(r, from_attributes=True) for r in rows]

    def domain_infos(self) -> list[DomainInfo]:
        with self.sessions() as session:
            rows = session.execute(
                select(models.Document.domain_id, models.Document.title, models.DocumentVersion)
                .join(models.DocumentVersion)
                .order_by(models.DocumentVersion.valid_from)
            ).all()
        versions: dict[str, list[IndexedVersion]] = {}
        for domain_id, title, version in rows:
            versions.setdefault(domain_id, []).append(
                IndexedVersion(
                    document_title=title,
                    version_label=version.version_label,
                    valid_from=version.valid_from,
                    valid_until=version.valid_until,
                    source_url=version.source_url,
                )
            )
        return [
            DomainInfo(
                id=d.id,
                name=d.name,
                language=d.language,
                description=d.description,
                disclaimer=d.disclaimer,
                versions=versions.get(d.id, []),
            )
            for d in self.domains.values()
        ]


def _message(row: models.ChatMessage) -> ConversationMessage:
    payload: dict[str, Any] = row.payload or {}
    status = payload.get("status")
    return ConversationMessage(
        id=row.id,
        role="assistant" if row.role == "assistant" else "user",
        content=row.content,
        created_at=row.created_at,
        status=ChatStatus(status) if status else None,
        citations=[Citation.model_validate(c) for c in payload.get("citations", [])],
    )
