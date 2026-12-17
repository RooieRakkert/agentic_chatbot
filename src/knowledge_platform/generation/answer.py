"""Generate an answer from an evidence package, then check its citations server-side.

The model may only cite passage labels from the package; the citation metadata (document,
section, page, URL) is copied from the stored evidence, never taken from the model. An
answer that cites nothing, or cites a label that is not in the package, is rejected and
turned into an abstention. Inline markers are renumbered [1], [2], ... to match the
citation list.
"""

import json
import logging
import re
from dataclasses import dataclass, field, replace
from importlib import resources
from typing import Any

from knowledge_platform.contracts import (
    ChatStatus,
    Citation,
    DomainConfig,
    Evidence,
    LLMClient,
    LLMError,
    ResponseDetail,
)
from knowledge_platform.generation.context import EvidencePackage

log = logging.getLogger(__name__)

PROMPT_VERSION = "answer_v2"
SUPPORTING_TEXT_CHARS = 400
LABEL = re.compile(r"\bE\d+\b")
# "[E1]", and also what smaller models write: "[E1, E2]", "[E1, section 7.4.1 part 1]".
INLINE_CITATION = re.compile(r"\[([^\[\]]*?\bE\d+\b[^\[\]]*)\]")

DETAIL_INSTRUCTIONS = {
    ResponseDetail.BRIEF: "Answer in one to three sentences.",
    ResponseDetail.STANDARD: "Answer in a short paragraph or a few bullet points.",
    ResponseDetail.DETAILED: "Answer thoroughly, covering every condition and exception.",
}

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": [status.value for status in ChatStatus]},
        "answer": {"type": "string"},
        "cited_evidence": {"type": "array", "items": {"type": "string"}},
        "clarification_question": {"type": "string"},
        "abstention_reason": {"type": "string"},
    },
    "required": [
        "status",
        "answer",
        "cited_evidence",
        "clarification_question",
        "abstention_reason",
    ],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Answer:
    status: ChatStatus
    answer: str | None = None
    citations: list[Citation] = field(default_factory=list)
    clarification_question: str | None = None
    abstention_reason: str | None = None
    evidence: list[Evidence] = field(default_factory=list)  # what the model was shown


def abstain(domain: DomainConfig, reason: str) -> Answer:
    return Answer(ChatStatus.ABSTAINED, answer=domain.abstention_message, abstention_reason=reason)


def system_prompt(domain: DomainConfig, persona: str, detail: ResponseDetail) -> str:
    template = resources.files(__package__).joinpath(f"prompts/{PROMPT_VERSION}.md")
    return template.read_text(encoding="utf-8").format(
        domain_name=domain.name,
        domain_description=domain.description.strip(),
        persona=persona.strip(),
        scope="\n".join(f"- {item}" for item in domain.scope),
        out_of_scope="\n".join(f"- {item}" for item in domain.out_of_scope) or "- (none listed)",
        language=domain.language,
        detail_instruction=DETAIL_INSTRUCTIONS[detail],
    )


def generate_answer(
    question: str,
    domain: DomainConfig,
    package: EvidencePackage,
    llm: LLMClient,
    *,
    persona: str = "",
    detail: ResponseDetail = ResponseDetail.STANDARD,
) -> Answer:
    """Raises LLMError when the provider fails; everything else becomes a controlled Answer."""
    if not package.items:
        return abstain(domain, "no relevant passages were found")
    user = f"Evidence:\n\n{package.render()}\n\nQuestion: {question}"
    raw = llm.complete(
        system_prompt(domain, persona, detail),
        [{"role": "user", "content": user}],
        json_schema=ANSWER_SCHEMA,
    )
    try:
        reply = json.loads(raw)
        status = ChatStatus(reply["status"])
    except (ValueError, KeyError, TypeError) as exc:
        raise LLMError(f"model reply is not valid answer JSON: {exc}") from exc
    return replace(validate(reply, status, package, domain), evidence=list(package.items.values()))


def validate(
    reply: dict[str, Any], status: ChatStatus, package: EvidencePackage, domain: DomainConfig
) -> Answer:
    if status == ChatStatus.ABSTAINED:
        return abstain(domain, reply.get("abstention_reason") or "the sources do not cover this")
    if status == ChatStatus.NEEDS_CLARIFICATION:
        question = (reply.get("clarification_question") or "").strip()
        if question:
            return Answer(status, clarification_question=question)
        return abstain(domain, "the question is ambiguous")

    text = (reply.get("answer") or "").strip()
    inline = [label for group in INLINE_CITATION.findall(text) for label in LABEL.findall(group)]
    cited = list(dict.fromkeys([*reply.get("cited_evidence", []), *inline]))
    unknown = [label for label in cited if label not in package.items]
    if unknown or not cited or not text:
        log.warning("rejected answer: cited=%s unknown=%s", cited, unknown)
        return abstain(domain, "the answer could not be verified against the sources")
    # The reader sees citations numbered 1, 2, ... in the order they are listed.
    text = INLINE_CITATION.sub(
        lambda found: "".join(f"[{cited.index(label) + 1}]" for label in LABEL.findall(found[1])),
        text,
    )
    return Answer(
        ChatStatus.ANSWERED,
        answer=text,
        citations=[to_citation(package.items[label]) for label in cited],
    )


def to_citation(evidence: Evidence) -> Citation:
    body = evidence.text.split("\n", 1)[-1]  # drop the section path line
    if len(body) > SUPPORTING_TEXT_CHARS:
        body = body[:SUPPORTING_TEXT_CHARS].rsplit(" ", 1)[0] + " ..."
    return Citation(
        evidence_id=evidence.id,
        document_version_id=evidence.document_version_id,
        section_id=evidence.section_id,
        document_title=evidence.document_title,
        version_label=evidence.version_label,
        section_path=evidence.section_path,
        page_start=evidence.page_start,
        source_url=evidence.source_url,
        supporting_text=body,
    )
