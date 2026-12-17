import pytest

from knowledge_platform.contracts import RetrievalConfig, SearchMode, Vocabulary
from knowledge_platform.retrieval.fusion import reciprocal_rank_fusion
from knowledge_platform.retrieval.query import expand_query

VOCABULARY = Vocabulary(synonyms=[["side job", "secondary activity"], ["sick", "illness"]])


def test_expansion_adds_synonyms_and_keeps_the_question() -> None:
    expanded = expand_query("May I have a Side Job?", VOCABULARY)
    assert expanded.startswith("May I have a Side Job?")
    assert "secondary activity" in expanded
    assert "illness" not in expanded


def test_expansion_matches_whole_words_only() -> None:
    assert expand_query("Is sickle-cell covered?", VOCABULARY) == "Is sickle-cell covered?"
    assert "illness" in expand_query("I am sick.", VOCABULARY)


def test_rrf_rewards_agreement_between_rankings() -> None:
    fused = reciprocal_rank_fusion([["a", "b"], ["b", "c"]], k=60)
    assert fused == ["b", "a", "c"]  # found by both beats first in one


def test_rrf_is_deterministic_on_ties() -> None:
    assert reciprocal_rank_fusion([["a"], ["b"]]) == ["a", "b"]
    assert reciprocal_rank_fusion([]) == []


def test_domain_overrides_merge_onto_defaults() -> None:
    merged = RetrievalConfig().merged({"mode": "vector", "k": 5})
    assert merged.mode == SearchMode.VECTOR
    assert merged.k == 5
    assert merged.rrf_k == RetrievalConfig().rrf_k
    with pytest.raises(ValueError, match="colour"):
        RetrievalConfig().merged({"colour": "blue"})
