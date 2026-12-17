"""Deterministic answer checks (blueprint §11.2 "validate citations, numbers and output policy")."""

import re

from knowledge_platform.generation.answer import Answer

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
CITATION_MARK = re.compile(r"\[\d+\]")


def _numbers(text: str) -> set[str]:
    return {_plain(n) for n in NUMBER.findall(text)}


def _plain(number: str) -> str:
    """'1.234,5' and '1,234.5' -> '12345': compare digits only, whatever the separators."""
    return re.sub(r"\D", "", number)


def unsupported_numbers(answer: Answer, question: str) -> list[str]:
    """Numbers in the answer that appear neither in the evidence shown to the model (text,
    section labels, document title and version) nor in the question. Citation marks such as
    [1] are ignored."""
    text = CITATION_MARK.sub(" ", answer.answer or "")
    known = _numbers(question)
    for evidence in answer.evidence:
        known |= _numbers(f"{evidence.text} {evidence.document_title} {evidence.version_label}")
        known |= {_plain(ref.label) for ref in evidence.section_path if ref.label}
    found = NUMBER.findall(text)
    return sorted({n for n in found if _plain(n) not in known}, key=found.index)


def uncited_groups(answer: Answer, compared: list[tuple[str, str]]) -> list[str]:
    """Compared sections (level, label) that no citation of the answer points into."""
    cited = {
        (ref.level, (ref.label or "").lower()) for c in answer.citations for ref in c.section_path
    }
    return [label for level, label in compared if (level, label) not in cited]
