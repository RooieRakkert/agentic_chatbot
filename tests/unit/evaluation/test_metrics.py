"""Metrics are pure functions: checked against hand-computed values."""

import math

import pytest

from knowledge_platform.contracts import SectionRef
from knowledge_platform.contracts.evaluation import EvalCase, parse_reference
from knowledge_platform.evaluation import metrics as m


def path(*steps: str) -> list[SectionRef]:
    refs = []
    for step in steps:
        level, label = step.split(":")
        refs.append(SectionRef(level=level, display_name=level.title(), label=label))
    return refs


ARTICLE = path("chapter:7", "subchapter:7.4", "article:7.4.1", "paragraph:2")
OTHER = path("chapter:6", "article:6.1", "paragraph:1")
APPENDIX = path("appendix:C", "article:4.2")


def test_references_match_in_order_with_gaps() -> None:
    assert m.matches(ARTICLE, "article:7.4.1")
    assert m.matches(ARTICLE, "article:7.4.1/paragraph:2")
    assert m.matches(ARTICLE, "chapter:7/article:7.4.1")
    assert not m.matches(ARTICLE, "article:7.4.1/paragraph:3")
    assert m.matches(APPENDIX, "appendix:c/article:4.2")  # labels ignore case
    assert not m.matches(OTHER, "appendix:C/article:4.2")


def test_grade_gives_partial_credit_to_siblings() -> None:
    assert m.grade(ARTICLE, ["article:7.4.1/paragraph:2"]) == 2
    assert m.grade(ARTICLE, ["article:7.4.1/paragraph:3"]) == 1
    assert m.grade(ARTICLE, ["article:6.1"]) == 0


def test_bad_reference_is_rejected() -> None:
    with pytest.raises(ValueError):
        parse_reference("article7.4.1")
    with pytest.raises(ValueError):
        EvalCase(
            case_id="x",
            category="c",
            question="q",
            expected_behavior="answer",
            expected_sections=["nope"],
        )


def test_ranking_metrics() -> None:
    relevance = [0, 2, 0, 1]
    assert m.precision_at_k(relevance, 4) == 0.5
    assert m.hit_at_k(relevance, 1) == 0.0
    assert m.hit_at_k(relevance, 2) == 1.0
    assert m.reciprocal_rank(relevance) == 0.5
    assert m.average_precision(relevance) == pytest.approx((1 / 2 + 2 / 4) / 2)
    assert m.reciprocal_rank([0, 0]) == 0.0


def test_ndcg() -> None:
    assert m.ndcg_at_k([2], 5, expected_count=1) == 1.0
    assert m.ndcg_at_k([0, 0], 5, expected_count=1) == 0.0
    # one expected section found at rank 2 of 2: DCG = 3/log2(3), ideal = 3/log2(2)
    assert m.ndcg_at_k([0, 2], 5, expected_count=1) == pytest.approx(1 / math.log2(3))
    # two expected, only one found at rank 1
    assert m.ndcg_at_k([2, 0], 5, expected_count=2) == pytest.approx(3 / (3 + 3 / math.log2(3)))


def test_section_recall() -> None:
    refs = ["article:7.4.1", "article:9.3"]
    assert m.section_recall([ARTICLE, OTHER], refs) == 0.5
    assert m.section_recall([], refs) == 0.0


def test_fact_coverage_needs_the_numbers() -> None:
    text = "De eindejaarsuitkering bedraagt 8,33% van het salaris en wordt in december betaald."
    assert m.fact_found("8,33% van het salaris", m.tokens(text))
    assert m.fact_found("uitbetaald in december", m.tokens(text)) is False  # paraphrase: judge
    assert not m.fact_found("8,5% van het salaris", m.tokens(text))
    assert m.fact_coverage(["8,33%", "december"], text) == 1.0


def test_percentile_and_mean() -> None:
    assert m.percentile([1, 2, 3, 4], 50) == 2
    assert m.percentile([1, 2, 3, 4], 95) == 4
    assert math.isnan(m.mean([]))
