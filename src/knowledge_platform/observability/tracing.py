"""OpenTelemetry traces (blueprint §17.1, ADR-018). Off unless KP_OTEL_ENDPOINT is set: then
every request becomes a trace with spans for the HTTP call, each agent step, each retrieval
stage, each model call and each tool call, exported over OTLP/HTTP (e.g. to Jaeger).

Without an endpoint the OpenTelemetry API is a no-op, so the helpers below cost nothing."""

import functools
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

SERVICE_NAME = "knowledge-platform"
tracer = trace.get_tracer("knowledge_platform")
Attribute = str | int | float | bool


def configure_tracing(endpoint: str | None) -> bool:
    """Send spans to an OTLP/HTTP collector at `endpoint` (e.g. http://jaeger:4318)."""
    if not endpoint:
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return True


@contextmanager
def span(name: str, **attributes: Attribute | None) -> Iterator[Span]:
    with tracer.start_as_current_span(name) as current:
        _set(current, attributes)
        try:
            yield current
        except Exception as exc:
            current.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def traced[F: Callable[..., Any]](name: str) -> Callable[[F], F]:
    """Decorator: run the function inside a span called `name`."""

    def wrap(function: F) -> F:
        @functools.wraps(function)
        def inner(*args: Any, **kwargs: Any) -> Any:
            with span(name):
                return function(*args, **kwargs)

        return inner  # type: ignore[return-value]

    return wrap


def record_stage(name: str, started: float, **attributes: Attribute | None) -> None:
    """A finished child span for a stage timed with time.perf_counter() from `started`."""
    end = time.time_ns()
    start = end - int((time.perf_counter() - started) * 1e9)
    stage = tracer.start_span(name, start_time=start)
    _set(stage, attributes)
    stage.end(end_time=end)


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


def _set(target: Span, attributes: dict[str, Attribute | None]) -> None:
    for key, value in attributes.items():
        if value is not None:
            target.set_attribute(key, value)
