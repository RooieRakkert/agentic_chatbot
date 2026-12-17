"""Structured data end to end on Postgres (Phase 7): datasets, calculators, guarded Text2SQL
and the agent's calculation route. `_fixture` ships an approved fee table and a draft rule."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_platform.api.app import create_app
from knowledge_platform.chat import ChatService
from knowledge_platform.storage import LocalBlobStore
from knowledge_platform.structured import datasets as ds
from knowledge_platform.structured.calculators import CalculationError, Calculators
from knowledge_platform.structured.text2sql import READONLY_ROLE, ApprovedData, QueryRejected
from tests.fakes import ScriptedLLM, answered
from tests.unit.structured.test_formula_and_guard import REJECTED

CURATOR = {"X-User-Id": "carol", "X-User-Role": "curator"}
SPRING_2025 = date(2025, 5, 1)


@pytest.fixture(scope="module")
def loaded(service: ChatService, domains_dir: Path) -> ChatService:
    domain = service.domains["_fixture"]
    counts = ds.load(ds.load_datasets(domains_dir / "_fixture"), domain, service.sessions)
    assert counts == {"fee_rules": 1, "plot_fees": 6}
    return service


@pytest.fixture
def calculators(loaded: ChatService) -> Calculators:
    return Calculators(loaded.sessions)


def run(calculators: Calculators, loaded: ChatService, name: str, on: date, **inputs: Any) -> Any:
    return calculators.run(loaded.domains["_fixture"], name, inputs, on)


# --- datasets ---------------------------------------------------------------------------


def test_extraction_reproduces_the_reviewed_rows(loaded: ChatService, domains_dir: Path) -> None:
    pack = domains_dir / "_fixture"
    reviewed = ds.load_datasets(pack)["plot_fees"]
    blobs = LocalBlobStore(loaded.settings.blob_dir)
    extracted, report = ds.extract(reviewed, loaded.domains["_fixture"], loaded.sessions, blobs)

    assert report.problems == []
    assert [(r.key, r.value, r.effective_from) for r in extracted.rows] == [
        (r.key, r.value, r.effective_from) for r in reviewed.rows
    ]
    assert extracted.review_status == "draft"  # a fresh extraction always needs review
    assert extracted.rows[0].source_ref.startswith("p. ")


def test_loaded_rows_point_to_their_source_section(loaded: ChatService) -> None:
    with loaded.sessions() as session:
        rows = session.execute(
            text(
                "SELECT p.key, s.level, s.label FROM structured_provisions p "
                "JOIN sections s ON s.id = p.source_section_id WHERE p.dataset = 'plot_fees'"
            )
        ).all()
    assert len(rows) == 6
    assert {(level, label) for _, level, label in rows} == {("table", "1")}


# --- calculators --------------------------------------------------------------------------


def test_calculation_uses_the_value_valid_on_the_date(
    calculators: Calculators, loaded: ChatService
) -> None:
    result = run(calculators, loaded, "plot_fee", SPRING_2025, plot_size="Small", plots=2)
    assert result.result == Decimal("60.00")
    assert result.parameters[0].value == 30
    assert result.parameters[0].source_section_id is not None
    old = run(calculators, loaded, "plot_fee", date(2024, 6, 1), plot_size="Small", plots="2")
    assert old.result == Decimal("50.00")
    explained = result.explain()
    assert "fee * plots" in explained and "60" in explained and "Rule A2 table" in explained


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"plot_size": "Small"}, "missing input 'plots'"),
        ({"plot_size": "Small", "plots": 4}, "at most 3"),
        ({"plot_size": "Small", "plots": 1.5}, "whole number"),
        ({"plot_size": "Small", "plots": "two"}, "must be a number"),
        ({"plot_size": "Huge", "plots": 1}, "no approved value for plot_fees 'Huge'"),
        ({"plot_size": "Small", "plots": 1, "discount": 1}, "unknown input"),
    ],
)
def test_calculator_refuses_bad_or_missing_inputs(
    calculators: Calculators, loaded: ChatService, inputs: dict[str, Any], message: str
) -> None:
    with pytest.raises(CalculationError, match=message):
        run(calculators, loaded, "plot_fee", SPRING_2025, **inputs)


def test_draft_values_are_never_used(calculators: Calculators, loaded: ChatService) -> None:
    with pytest.raises(CalculationError, match="no approved value for fee_rules"):
        run(calculators, loaded, "reduced_fee", SPRING_2025, plot_size="Small")


# --- guarded Text2SQL -----------------------------------------------------------------------


def test_query_sees_only_approved_rows_of_its_domain(loaded: ChatService) -> None:
    data = ApprovedData(loaded.sessions)
    result = data.query(
        "SELECT dataset, key, value_numeric FROM approved_provisions ORDER BY key", "_fixture"
    )
    assert {row[0] for row in result.rows} == {"plot_fees"}  # fee_rules is a draft
    assert len(result.rows) == 6
    assert data.query("SELECT count(*) FROM approved_provisions", "other").rows == [[0]]


def test_query_sources_follow_the_filtered_dataset(loaded: ChatService) -> None:
    data = ApprovedData(loaded.sessions)
    sql = "SELECT key FROM approved_provisions WHERE dataset = 'plot_fees'"
    assert len(data.source_sections(sql, "_fixture", SPRING_2025)) == 1
    assert (
        data.source_sections("SELECT key FROM approved_provisions", "_fixture", SPRING_2025) == []
    )


@pytest.mark.parametrize("sql", REJECTED)
def test_query_rejects_writes_and_other_tables(loaded: ChatService, sql: str) -> None:
    with pytest.raises(QueryRejected):
        ApprovedData(loaded.sessions).query(sql, "_fixture")


def test_read_only_role_cannot_read_tables_or_write(loaded: ChatService) -> None:
    """The second layer, without the validator: the role itself is limited."""
    for statement in (
        "SELECT count(*) FROM structured_provisions",
        "SELECT count(*) FROM sections",
        "DELETE FROM structured_provisions",
    ):
        with loaded.sessions() as session:
            session.execute(text(f"SET LOCAL ROLE {READONLY_ROLE}"))
            with pytest.raises(DBAPIError):
                session.execute(text(statement))
            session.rollback()


def test_database_errors_are_not_shown(loaded: ChatService) -> None:
    sql = "SELECT CAST(dataset AS INT) FROM approved_provisions"  # valid SQL, fails at runtime
    with pytest.raises(QueryRejected, match=r"^the query could not be run$"):
        ApprovedData(loaded.sessions).query(sql, "_fixture")


# --- the agent's calculation route -----------------------------------------------------------


@pytest.fixture
def llm(loaded: ChatService) -> ScriptedLLM:
    fresh = ScriptedLLM()
    fresh.intent = "calculation"
    loaded.llm = fresh
    return fresh


@pytest.fixture
def client(loaded: ChatService) -> TestClient:
    return TestClient(create_app(loaded))


def ask(client: TestClient, message: str) -> Any:
    response = client.post(
        "/api/v1/chat",
        json={"domain_id": "_fixture", "message": message, "question_date": "2025-05-01"},
        headers=CURATOR,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_calculation_is_answered_from_the_computed_result(
    client: TestClient, llm: ScriptedLLM
) -> None:
    llm.plan = {
        "action": "calculate",
        "calculator": "plot_fee",
        "inputs": [{"name": "plot_size", "value": "Small"}, {"name": "plots", "value": "2"}],
    }
    llm.reply = lambda system, user: answered("Two small plots cost 60.00 EUR a year [E1].", ["E1"])

    body = ask(client, "What do I pay for two small plots?")

    assert body["status"] == "answered", (body["workflow"], body["abstention_reason"])
    assert body["workflow"][2:4] == ["structured:calculate", "check_evidence"]
    assert body["workflow"][-1] == "validate"
    assert body["citations"][0]["section_path"][-1]["label"] == "1"  # the fee table
    shown = body["evidence"][0]["text"]
    assert "result: 60.00 (60) EUR per year" in shown and "fee * plots" in shown
    assert "exact result computed by the system" in llm.calls[0][1]
    assert "plot_fee: Yearly fee" in llm.plan_calls[0][0]  # calculators offered to the model


def test_missing_input_is_asked_back(client: TestClient, llm: ScriptedLLM) -> None:
    llm.plan = {"action": "ask", "clarification_question": "How many plots do you rent?"}

    body = ask(client, "What do I pay for small plots?")

    assert body["status"] == "needs_clarification"
    assert body["clarification_question"] == "How many plots do you rent?"
    assert llm.calls == []  # no answer generated


def test_approved_data_query_is_answered(client: TestClient, llm: ScriptedLLM) -> None:
    llm.plan = {
        "action": "query",
        "sql": "SELECT key, value_numeric FROM approved_provisions "
        "WHERE dataset = 'plot_fees' AND effective_from = DATE '2025-01-01' ORDER BY key",
    }
    llm.reply = lambda system, user: answered("Large costs 60 [E1].", ["E1"])

    body = ask(client, "List the plot fees")

    assert body["status"] == "answered", body
    assert "structured:query" in body["workflow"]
    assert "Large | 60" in body["evidence"][0]["text"]


@pytest.mark.parametrize(
    "plan",
    [
        {"action": "query", "sql": "DELETE FROM structured_provisions"},
        {"action": "query", "sql": "SELECT * FROM conversations"},
        {"action": "calculate", "calculator": "reduced_fee", "inputs": []},
        {"action": "calculate", "calculator": "no_such_calculator"},
        {"action": "none"},
    ],
)
def test_failed_or_unsafe_plans_fall_back_to_search(
    client: TestClient, llm: ScriptedLLM, plan: dict[str, Any]
) -> None:
    llm.plan = plan
    llm.reply = lambda system, user: answered("Small plots cost 30 EUR [E1].", ["E1"])

    body = ask(client, "What does a small plot cost?")

    assert body["status"] == "answered"
    assert "search" in body["workflow"]
    tool_failed = plan["action"] != "none"
    assert any(step.endswith(":failed") for step in body["workflow"]) == tool_failed
