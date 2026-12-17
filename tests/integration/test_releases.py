"""Corpus releases decide which versions answer; publish and rollback per domain."""

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete

from knowledge_platform import releases
from knowledge_platform.chat import ChatService
from knowledge_platform.contracts import RetrievalConfig
from knowledge_platform.db import models
from knowledge_platform.retrieval.hybrid import HybridRetriever


@pytest.fixture
def clean(service: ChatService) -> Iterator[None]:
    yield
    with service.sessions.begin() as session:
        session.execute(delete(models.CorpusRelease))


def versions_answering(service: ChatService, on: date) -> list[str]:
    retriever = service.retriever
    assert isinstance(retriever, HybridRetriever)
    domain = service.domains["_fixture"]
    found = retriever.retrieve("fees", domain, on_date=on, config=RetrievalConfig(k=8))
    return sorted({e.version_label for e in found})


def test_only_the_published_release_answers(service: ChatService, clean: None) -> None:
    sessions = service.sessions
    assert versions_answering(service, date(2024, 6, 1)) == ["2024"]  # no release yet: all

    full = releases.create(sessions, "_fixture", "r1", embedding_model="hashing-256")
    assert [v["version_label"] for v in full.manifest["versions"]] == ["2024", "2025"]
    releases.publish(sessions, "_fixture", "r1")
    assert versions_answering(service, date(2024, 6, 1)) == ["2024"]

    # A release without 2024 (e.g. the old version withdrawn) stops 2024 from answering.
    releases.create(sessions, "_fixture", "r2", embedding_model="hashing-256")
    with sessions.begin() as session:
        r2 = session.query(models.CorpusRelease).filter_by(label="r2").one()
        v2024 = session.query(models.DocumentVersion).filter_by(version_label="2024").one()
        session.execute(
            delete(models.corpus_release_versions).where(
                models.corpus_release_versions.c.corpus_release_id == r2.id,
                models.corpus_release_versions.c.document_version_id == v2024.id,
            )
        )
    releases.publish(sessions, "_fixture", "r2")
    assert versions_answering(service, date(2024, 6, 1)) == []
    assert versions_answering(service, date(2025, 6, 1)) == ["2025"]

    back = releases.rollback(sessions, "_fixture")
    assert back.label == "r1"
    assert versions_answering(service, date(2024, 6, 1)) == ["2024"]
    statuses = {r.label: r.status for r in releases.list_releases(sessions, "_fixture")}
    assert statuses == {"r1": "published", "r2": "retired"}


def test_duplicate_label_and_empty_rollback_fail(service: ChatService, clean: None) -> None:
    releases.create(service.sessions, "_fixture", "r1", embedding_model="hashing-256")
    with pytest.raises(releases.ReleaseError, match="already exists"):
        releases.create(service.sessions, "_fixture", "r1", embedding_model="hashing-256")
    with pytest.raises(releases.ReleaseError, match="no earlier published release"):
        releases.rollback(service.sessions, "_fixture")
