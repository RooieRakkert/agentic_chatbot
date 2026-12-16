"""Evaluation metrics (blueprint §13.1). Pure functions over plain lists, so they are easy to test.

`relevance` is the graded relevance of each retrieved passage, in rank order:
2 = inside an expected section; 1 = a sibling inside the same parent as an expected section
(e.g. another paragraph of the expected article); 0 = unrelated.
"""

import math
import re
import statistics
from collections.abc import Sequence

from knowledge_platform.contracts import SectionRef
from knowledge_platform.contracts.evaluation import parse_reference

TOKEN = re.compile(r"\d+(?:[.,]\d+)*|\w+")
FACT_COVERAGE_THRESHOLD = 0.8


# --- Matching retrieved sections to expected references ------------------------------


def _contains(path: Sequence[tuple[str, str]], wanted: Sequence[tuple[str, str]]) -> bool:
    """`wanted` appears in `path` in order (gaps allowed): chapter levels need not be given."""
    position = 0
    for step in path:
        if position < len(wanted) and step == wanted[position]:
            position += 1
    return position == len(wanted)


def _normalise(path: Sequence[SectionRef]) -> list[tuple[str, str]]:
    return [(ref.level, (ref.label or "").lower()) for ref in path]


def _wanted(reference: str) -> list[tuple[str, str]]:
    return [(level, label.lower()) for level, label in parse_reference(reference)]


def matches(path: Sequence[SectionRef], reference: str) -> bool:
    return _contains(_normalise(path), _wanted(reference))


def grade(path: Sequence[SectionRef], references: Sequence[str]) -> int:
    steps = _normalise(path)
    best = 0
    for reference in references:
        wanted = _wanted(reference)
        if _contains(steps, wanted):
            return 2
        if len(wanted) > 1 and _contains(steps, wanted[:-1]):
            best = 1
    return best


def section_recall(paths: Sequence[Sequence[SectionRef]], references: Sequence[str]) -> float:
    """Fraction of expected sections with at least one passage among `paths`."""
    if not references:
        return 0.0
    found = sum(any(matches(path, ref) for path in paths) for ref in references)
    return found / len(references)


# --- Ranking metrics --------------------------------------------------------------------


def precision_at_k(relevance: Sequence[int], k: int) -> float:
    return sum(1 for r in relevance[:k] if r > 0) / k


def hit_at_k(relevance: Sequence[int], k: int) -> float:
    return 1.0 if any(r > 0 for r in relevance[:k]) else 0.0


def reciprocal_rank(relevance: Sequence[int]) -> float:
    for rank, r in enumerate(relevance, start=1):
        if r > 0:
            return 1 / rank
    return 0.0


def average_precision(relevance: Sequence[int]) -> float:
    """AP over the retrieved list, normalised by the relevant passages retrieved.

    The number of relevant passages in the whole corpus is unknown (an expected article can
    have any number of chunks), so recall is reported separately as section recall.
    """
    hits, total = 0, 0.0
    for rank, r in enumerate(relevance, start=1):
        if r > 0:
            hits += 1
            total += hits / rank
    return total / hits if hits else 0.0


def ndcg_at_k(relevance: Sequence[int], k: int, expected_count: int) -> float:
    """nDCG with graded gains. The ideal list has one fully relevant passage per expected
    section (or more, if more were retrieved), followed by the partial ones."""

    def dcg(gains: Sequence[int]) -> float:
        return sum(((1 << g) - 1) / math.log2(rank + 2) for rank, g in enumerate(gains[:k]))

    full = max(expected_count, sum(1 for r in relevance if r == 2))
    ideal = [2] * full + [r for r in relevance if r == 1]
    best = dcg(ideal)
    return dcg(relevance) / best if best else 0.0


# --- Facts --------------------------------------------------------------------------


def tokens(text: str) -> set[str]:
    return set(TOKEN.findall(text.lower()))


def fact_found(fact: str, text_tokens: set[str]) -> bool:
    """Lexical check: most of the fact's words and all of its numbers occur in the text.

    A cheap, transparent proxy; the LLM judge handles paraphrases.
    """
    words = {t for t in tokens(fact) if len(t) > 2 or t[0].isdigit()}
    if not words:
        return True
    numbers = {t for t in words if t[0].isdigit()}
    if not numbers <= text_tokens:
        return False
    return len(words & text_tokens) / len(words) >= FACT_COVERAGE_THRESHOLD


def fact_coverage(facts: Sequence[str], text: str) -> float:
    if not facts:
        return 0.0
    found = tokens(text)
    return sum(fact_found(fact, found) for fact in facts) / len(facts)


# --- Aggregation --------------------------------------------------------------------


def mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else float("nan")


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[index]
