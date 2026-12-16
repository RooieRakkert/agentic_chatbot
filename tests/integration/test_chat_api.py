"""End to end through the HTTP API: `_fixture` pack ingested, embedded and searched in
Postgres; only the LLM is scripted (no API key needed)."""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import sessionmaker

from knowledge_platform.api.app import create_app
from knowledge_platform.chat import ChatService
from knowledge_platform.config import Settings
from knowledge_platform.domains import load_domain
from knowledge_platform.embedding.hashing import HashingEmbedder
from knowledge_platform.ingestion.embeddings import embed_domain
from knowledge_platform.ingestion.pipeline import IngestContext, ingest_domain
from knowledge_platform.retrieval import VectorRetriever
from knowledge_platform.storage import LocalBlobStore
from tests.fakes import ScriptedLLM, abstained, answered

USER = {"X-User-Id": "alice"}


@pytest.fixture(scope="module")
def service(
    engine: Engine, domains_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[ChatService]:
    tmp = tmp_path_factory.mktemp("chat")
    settings = Settings(
        domains_dir=domains_dir,
        blob_dir=tmp / "blobs",
        report_dir=tmp / "reports",
        min_evidence_score=0.2,  # hashing-embedder scores are lower than real ones
        retrieval_k=3,
    )
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    pack = domains_dir / "_fixture"
    domain = load_domain(pack)
    ingest_domain(
        domain, pack, IngestContext(sessions, LocalBlobStore(settings.blob_dir), settings)
    )
    embedder = HashingEmbedder()
    embed_domain(domain.id, sessions, embedder)
    yield ChatService(
        sessions=sessions,
        retriever=VectorRetriever(sessions, embedder),
        llm=ScriptedLLM(),
        domains={domain.id: domain},
        settings=settings,
    )
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE domains, ingestion_runs CASCADE"))


@pytest.fixture
def llm(service: ChatService) -> ScriptedLLM:
    fresh = ScriptedLLM()
    service.llm = fresh
    return fresh


@pytest.fixture
def client(service: ChatService) -> TestClient:
    return TestClient(create_app(service))


def ask(client: TestClient, message: str, **extra: Any) -> Any:
    response = client.post(
        "/api/v1/chat", json={"domain_id": "_fixture", "message": message, **extra}, headers=USER
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_answerable_question_gets_a_verified_citation(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: answered("Before 09:00 and after 19:00 [E1].", ["E1"])

    body = ask(client, "When is watering with the hose allowed?")

    assert body["status"] == "answered"
    [citation] = body["citations"]
    assert citation["section_path"][-1]["label"] == "B2"  # from the database, not the model
    assert citation["document_title"] == "Greenfield Community Garden Handbook 2025"
    assert "hose is allowed before 09:00" in citation["supporting_text"]
    assert citation["version_label"] == "2025"
    assert "[E1] Greenfield Community Garden Handbook 2025 (2025): Part II" in llm.calls[0][1]


def test_exact_reference_is_retrieved_first(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: answered("See [E1].", ["E1"])

    body = ask(client, "what does rule c1 say")

    assert body["citations"][0]["section_path"][-1]["label"] == "C1"


def test_invented_evidence_id_is_rejected(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: answered("Free on Sundays [E42].", ["E42"])

    body = ask(client, "When is watering with the hose allowed?")

    assert body["status"] == "abstained"
    assert body["citations"] == []
    assert "verified" in body["abstention_reason"]


def test_out_of_scope_question_abstains(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: abstained("This is outside the handbook.")

    body = ask(client, "What are the opening hours of the city library?")

    assert body["status"] == "abstained"
    assert body["answer"]  # the domain's abstention message


def test_no_relevant_evidence_abstains_without_the_llm(
    client: TestClient, llm: ScriptedLLM
) -> None:
    body = ask(client, "xylophone quantum zeppelin")

    assert body["status"] == "abstained"
    assert llm.calls == []


def test_question_date_selects_the_valid_version(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: answered("See [E1].", ["E1"])

    body = ask(client, "rule a2 fees", question_date="2024-06-01")

    [citation] = body["citations"]
    assert citation["version_label"] == "2024"
    assert citation["supporting_text"].endswith("Members over 65 pay half the fee.")


def test_conversation_and_feedback_are_stored(client: TestClient, llm: ScriptedLLM) -> None:
    llm.reply = lambda system, user: answered("From 07:00 [E1].", ["E1"])
    first = ask(client, "When does the garden open?")
    second = ask(client, "And rule b2?", conversation_id=first["conversation_id"])

    conversation = client.get(f"/api/v1/conversations/{first['conversation_id']}", headers=USER)
    feedback = client.post(
        "/api/v1/feedback", json={"message_id": second["message_id"], "rating": 1}, headers=USER
    )
    someone_else = client.get(
        f"/api/v1/conversations/{first['conversation_id']}", headers={"X-User-Id": "bob"}
    )

    assert second["conversation_id"] == first["conversation_id"]
    messages = conversation.json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    assert messages[1]["citations"][0]["section_path"]
    assert feedback.status_code == 204
    assert someone_else.status_code == 404


def test_domains_lists_indexed_versions(client: TestClient) -> None:
    response = client.get("/api/v1/domains", headers=USER)

    [domain] = response.json()
    assert domain["id"] == "_fixture"
    assert [v["version_label"] for v in domain["versions"]] == ["2024", "2025"]


def test_llm_outage_is_a_controlled_error(client: TestClient, llm: ScriptedLLM) -> None:
    llm.down = True
    request_id = str(uuid.uuid4())

    response = client.post(
        "/api/v1/chat",
        json={"domain_id": "_fixture", "message": "When does the garden open?"},
        headers={**USER, "X-Request-ID": request_id},
    )

    assert response.status_code == 503
    assert response.json()["error"] == {
        "code": "llm_unavailable",
        "message": "The answer service is unavailable.",
        "request_id": request_id,
    }
    assert response.headers["X-Request-ID"] == request_id


@pytest.mark.parametrize(
    ("headers", "body", "status", "code"),
    [
        ({}, {"domain_id": "_fixture", "message": "hi"}, 401, "unauthenticated"),
        (USER, {"domain_id": "nope", "message": "hi"}, 404, "not_found"),
        (USER, {"domain_id": "_fixture", "message": "x" * 4001}, 422, "invalid_request"),
        (USER, {"domain_id": "_fixture", "message": "hi", "role": "admin"}, 422, "invalid_request"),
    ],
)
def test_bad_requests_get_stable_error_codes(
    client: TestClient, headers: dict[str, str], body: dict[str, Any], status: int, code: str
) -> None:
    response = client.post("/api/v1/chat", json=body, headers=headers)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_health(client: TestClient) -> None:
    assert client.get("/health/live").json()["status"] == "ok"
    ready = client.get("/health/ready").json()
    assert ready["database"] is True
