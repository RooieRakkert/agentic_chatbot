"""Question -> evidence -> verified answer. Shared by the chat service and the evaluation runner,
so evaluations measure exactly what users get."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from knowledge_platform.config import Settings
from knowledge_platform.contracts import (
    DomainConfig,
    Evidence,
    LLMClient,
    ResponseDetail,
    RetrievalConfig,
    Retriever,
)
from knowledge_platform.generation.answer import Answer, abstain, generate_answer
from knowledge_platform.generation.context import build_package

PERSONA_FILE = Path("prompts/persona.md")


@dataclass(frozen=True)
class AnswerPipeline:
    retriever: Retriever
    llm: LLMClient
    settings: Settings

    def retrieval_config(self, domain: DomainConfig) -> RetrievalConfig:
        return self.settings.retrieval.merged(domain.retrieval)

    def retrieve(self, question: str, domain: DomainConfig, on_date: date | None) -> list[Evidence]:
        return self.retriever.retrieve(
            question,
            domain,
            on_date=on_date or date.today(),
            config=self.retrieval_config(domain),
        )

    def answer(
        self,
        question: str,
        domain: DomainConfig,
        evidence: list[Evidence],
        detail: ResponseDetail = ResponseDetail.STANDARD,
        pinned: Sequence[Evidence] = (),
    ) -> Answer:
        """Raises LLMError when the provider fails. `pinned` passages (e.g. a computed result)
        come first and are shown as they are, without parent expansion."""
        config = self.retrieval_config(domain)
        strong = [e for e in evidence if e.score >= config.min_evidence_score]
        if not strong:
            # Nothing worth showing the model: abstain without an LLM call.
            return abstain(domain, "no relevant passages were found")
        if config.parent_context:
            strong = self.retriever.with_parent_context(strong, domain)
        return generate_answer(
            question,
            domain,
            build_package([*pinned, *strong], self.settings.max_context_tokens),
            self.llm,
            persona=self.persona(domain),
            detail=detail,
        )

    def persona(self, domain: DomainConfig) -> str:
        path = self.settings.domains_dir / domain.id / PERSONA_FILE
        return path.read_text(encoding="utf-8") if path.is_file() else ""
