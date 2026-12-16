"""One chat turn: retrieve -> build the evidence package -> generate -> validate -> store.

Transport-agnostic: the API wraps this, tests call it directly.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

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
    FeedbackRequest,
    Identity,
    IndexedVersion,
    LLMClient,
    Retriever,
)
from knowledge_platform.db import models
from knowledge_platform.generation.answer import PROMPT_VERSION, Answer, abstain, generate_answer
from knowledge_platform.generation.context import build_package

log = logging.getLogger(__name__)

PERSONA_FILE = Path("prompts/persona.md")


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
            session.add(
                models.ChatMessage(
                    conversation_id=conversation_id, role="user", content=request.message
                )
            )
        answer = self._answer(request, domain)
        message_id = uuid.uuid4()
        with self.sessions.begin() as session:
            session.add(
                models.ChatMessage(
                    id=message_id,
                    conversation_id=conversation_id,
                    role="assistant",
                    content=answer.answer or answer.clarification_question or "",
                    payload={
                        "request_id": str(request_id),
                        "status": answer.status.value,
                        "citations": [c.model_dump(mode="json") for c in answer.citations],
                        "abstention_reason": answer.abstention_reason,
                        "prompt_version": PROMPT_VERSION,
                        "llm_model": self.settings.llm_model,
                    },
                )
            )
        return ChatResponse(
            conversation_id=conversation_id,
            message_id=message_id,
            request_id=request_id,
            status=answer.status,
            answer=answer.answer,
            citations=answer.citations,
            clarification_question=answer.clarification_question,
            abstention_reason=answer.abstention_reason,
        )

    def _answer(self, request: ChatRequest, domain: DomainConfig) -> Answer:
        evidence = self.retriever.retrieve(
            request.message,
            domain,
            on_date=request.question_date or date.today(),
            k=self.settings.retrieval_k,
        )
        strong = [e for e in evidence if e.score >= self.settings.min_evidence_score]
        if not strong:
            # Nothing worth showing the model: abstain without an LLM call.
            return abstain(domain, "no relevant passages were found")
        package = build_package(strong, self.settings.max_context_tokens)
        return generate_answer(
            request.message,
            domain,
            package,
            self.llm,
            persona=self._persona(domain),
            detail=request.response_detail,
        )

    def _persona(self, domain: DomainConfig) -> str:
        path = self.settings.domains_dir / domain.id / PERSONA_FILE
        return path.read_text(encoding="utf-8") if path.is_file() else ""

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
