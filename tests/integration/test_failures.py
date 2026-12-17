"""Failure tests (P6.E.2): database outage and an API restart in the middle of a conversation."""

from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from knowledge_platform.api.app import create_app
from knowledge_platform.chat import ChatService
from tests.fakes import ScriptedLLM, answered

USER = {"X-User-Id": "alice"}
UNREACHABLE = "postgresql+psycopg://kp:kp@127.0.0.1:1/none?connect_timeout=1"


def ask(client: TestClient, message: str, **extra: Any) -> Any:
    return client.post(
        "/api/v1/chat", json={"domain_id": "_fixture", "message": message, **extra}, headers=USER
    )


def test_database_outage_is_a_controlled_503(service: ChatService) -> None:
    down = sessionmaker(bind=create_engine(UNREACHABLE), expire_on_commit=False)
    client = TestClient(create_app(replace(service, sessions=down)))

    reply = ask(client, "When does the garden open?")
    ready = client.get("/health/ready")

    assert reply.status_code == 503
    assert reply.json()["error"]["code"] == "database_unavailable"
    assert "postgres" not in reply.text.lower()  # no driver details leak
    assert ready.status_code == 503
    assert client.get("/health/live").status_code == 200


def test_conversation_survives_an_api_restart(service: ChatService) -> None:
    llm = ScriptedLLM()
    llm.reply = lambda system, user: answered("From 07:00 [E1].", ["E1"])
    first = ask(TestClient(create_app(replace(service, llm=llm))), "When does the garden open?")

    restarted = ScriptedLLM()  # a new process: nothing kept in memory
    restarted.reply = lambda system, user: answered("The fee is 30 EUR [E1].", ["E1"])
    client = TestClient(create_app(replace(service, llm=restarted)))
    second = ask(
        client, "And how much does it cost?", conversation_id=first.json()["conversation_id"]
    )

    assert second.status_code == 200
    assert second.json()["conversation_id"] == first.json()["conversation_id"]
    history = client.get(f"/api/v1/conversations/{first.json()['conversation_id']}", headers=USER)
    assert [m["role"] for m in history.json()["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    # the history was reloaded from the database for the follow-up question
    assert "When does the garden open?" in restarted.understand_calls[0]
