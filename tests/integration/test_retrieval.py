"""Retrieval stages against the real database (fixture domain, hashing embedder)."""

from datetime import date

from knowledge_platform.chat import ChatService
from knowledge_platform.contracts import Evidence, RetrievalConfig, SearchMode

ON = date(2025, 6, 1)


def search(service: ChatService, query: str, **config: object) -> list[Evidence]:
    domain = service.domains["_fixture"]
    base = service.settings.retrieval.merged(domain.retrieval)
    return service.retriever.retrieve(
        query, domain, on_date=ON, config=RetrievalConfig.model_validate(base.model_dump() | config)
    )


def labels(evidence: list[Evidence]) -> list[str]:
    return [e.section_path[-1].label for e in evidence]


def test_lexical_search_stems_and_ranks(service: ChatService) -> None:
    assert labels(search(service, "Who settles disputes?", mode=SearchMode.LEXICAL))[0] == "C1"


def test_vocabulary_expansion_finds_everyday_words(service: ChatService) -> None:
    query = "Sprinkler okay?"
    assert labels(search(service, query, mode=SearchMode.LEXICAL, query_expansion=False)) == []
    assert labels(search(service, query, mode=SearchMode.LEXICAL))[0] == "B2"


def test_hybrid_keeps_exact_references_first_and_fills_k(service: ChatService) -> None:
    found = search(service, "What does rule B1 say about watering?", mode=SearchMode.HYBRID, k=3)
    assert labels(found)[0] == "B1"
    assert found[0].score == 1.0
    assert len(found) == 3
    assert len({e.chunk_id for e in found}) == 3


def test_only_versions_valid_on_the_date(service: ChatService) -> None:
    for evidence in search(service, "yearly fee", mode=SearchMode.HYBRID, k=8):
        assert evidence.version_label == "2025"


def test_parent_context_widens_and_merges(service: ChatService) -> None:
    domain = service.domains["_fixture"]
    found = search(service, "rule B1 and rule B2", k=2)
    assert labels(found) == ["B1", "B2"]
    widened = service.retriever.with_parent_context(found, domain)
    assert len(widened) == 1  # both rules sit in part II
    assert labels(widened) == ["II"]
    assert "Rule B1" in widened[0].text
    assert "Rule B2" in widened[0].text
    assert widened[0].score == found[0].score
