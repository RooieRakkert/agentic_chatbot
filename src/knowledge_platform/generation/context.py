"""The evidence package: a bounded, deduplicated, numbered list of passages for the prompt."""

from dataclasses import dataclass

from knowledge_platform.contracts import Evidence
from knowledge_platform.ingestion.chunking import PATH_SEPARATOR, approx_tokens


@dataclass(frozen=True)
class EvidencePackage:
    items: dict[str, Evidence]  # "E1" -> evidence, in rank order

    def render(self) -> str:
        """Prompt text: one block per passage with its label, location and text."""
        blocks = []
        for label, evidence in self.items.items():
            where = PATH_SEPARATOR.join(str(ref) for ref in evidence.section_path)
            page = f", p. {evidence.page_start}" if evidence.page_start else ""
            title = f"{evidence.document_title} ({evidence.version_label})"
            blocks.append(f"[{label}] {title}: {where}{page}\n{evidence.text}")
        return "\n\n".join(blocks)


def build_package(evidence: list[Evidence], max_tokens: int) -> EvidencePackage:
    """Keep evidence in rank order, drop duplicate texts, stop at the token budget."""
    items: dict[str, Evidence] = {}
    seen_texts: set[str] = set()
    used = 0
    for candidate in evidence:
        cost = approx_tokens(candidate.text)
        if candidate.text in seen_texts or (items and used + cost > max_tokens):
            continue
        items[f"E{len(items) + 1}"] = candidate
        seen_texts.add(candidate.text)
        used += cost
    return EvidencePackage(items)
