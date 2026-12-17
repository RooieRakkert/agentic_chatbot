"""Tracing (P6.C.3): one trace per chat turn with spans for the steps of blueprint §17.1."""

from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from knowledge_platform.api.app import create_app
from knowledge_platform.chat import ChatService
from tests.fakes import answered


def test_a_chat_turn_is_one_trace_with_a_span_per_step(service: ChatService) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    service.llm.reply = lambda system, user: answered("From 07:00 [E1].", ["E1"])  # type: ignore[attr-defined]
    app = create_app(service)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)

    body = (
        TestClient(app)
        .post(
            "/api/v1/chat",
            json={"domain_id": "_fixture", "message": "When does the garden open?"},
            headers={"X-User-Id": "alice"},
        )
        .json()
    )

    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert {"agent.understand", "agent.search", "agent.generate", "agent.validate"} <= names
    assert {"retrieval.embed", "retrieval.vector", "retrieval.lexical"} <= names
    assert "POST /api/v1/chat" in names
    assert {format(s.context.trace_id, "032x") for s in spans} == {body["trace_id"]}
