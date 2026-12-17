# ADR-018: Tracing, metrics, dashboards and alerts

**Status:** Accepted (2026-12-17)

## Context
Blueprint §17 asks for a trace per request (HTTP, intent, version resolution, retrieval stages,
generation, tools, citation validation), dashboards for the application, agent, retrieval,
model/cost and ingestion, and alerts with runbook links. It suggests OpenTelemetry plus
Langfuse, "avoiding duplicate instrumentation".

## Decision
- **OpenTelemetry only, off by default.** `KP_OTEL_ENDPOINT` switches it on and exports
  OTLP/HTTP. Spans: the HTTP request (FastAPI instrumentation), every agent step
  (`agent.understand`, `agent.resolve_version`, `agent.search`, ..., `agent.validate` =
  citation validation), every retrieval stage (`retrieval.embed`, `.exact`, `.vector`,
  `.lexical`, `.rerank`), every model call (`llm.complete`, with model and token counts) and every
  tool call (`tool.<name>`). The chat response carries the `trace_id`, which is also stored with
  the message, so a complaint leads straight to its trace.
- **No Langfuse for now.** What it would add is covered elsewhere: prompt versions are files
  named `*_vN.md` and recorded with every message and eval run; evaluation scores are the run
  files of ADR-015; token counts are on the spans and in Prometheus. Self-hosting Langfuse v3
  needs ClickHouse, Redis and object storage: four more services for a one-host deployment.
  Revisit when several people run prompt experiments in parallel.
- **Prometheus metrics** on `/metrics` (internal only): chat outcome, intent and latency by
  domain; HTTP requests and latency by route template; retrieval stage durations and empty
  searches; model call latency and tokens; tool calls; refusals.
- **An opt-in overlay** `docker-compose.observability.yml` adds Jaeger (traces), Prometheus
  (with the alert rules in `infra/prometheus/alerts.yml`, each with a `runbook_url`) and Grafana
  (one provisioned dashboard, anonymous read-only). All three bind to 127.0.0.1.

## Consequences
- Ingestion is a CLI job, not a service, so it has no scraped metrics: its QA reports and the
  admin page's ingestion runs are the ingestion dashboard for now.
- Alerts are visible in Prometheus and Grafana; delivering them to mail or chat needs an
  Alertmanager and a destination, to be added with the production host.
- Cost per request is tokens times a price; with the local model the price is zero, so the
  dashboard shows tokens, not euros.
- Licences: Jaeger and Prometheus Apache-2.0; Grafana AGPL-3.0, used unmodified as a separate
  service, which the AGPL allows without opening this code.
