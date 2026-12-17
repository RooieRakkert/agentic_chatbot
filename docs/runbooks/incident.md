# Investigate a bad answer or a failed request

Every response carries an `X-Request-ID` header; error bodies repeat it as `request_id`, and
the UI shows it in error messages.

1. **Find the request in the logs.** The API logs one JSON object per line:
   `docker compose logs api | Select-String <request id>`.
   Message text is not logged; you see the steps, warnings (e.g. `rejected answer`,
   `validation failed`) and errors.
2. **Find the stored answer.** Its payload has the request id, status, intent, workflow, tool
   calls (with duration and errors), the standalone question, citations, prompt version and model:
   ```powershell
   docker compose exec postgres psql -U kp -d knowledge_platform -c "select created_at, payload->'workflow', payload->'tool_calls', payload->>'abstention_reason' from messages where payload->>'request_id' = '<request id>'"
   ```
3. **Read the workflow.** `understand:<intent>` shows how the question was classified;
   `version:none` means no document version was valid on that date; `check_evidence:insufficient`
   means retrieval found nothing above the threshold; `validate:failed` + `repair` means the
   first answer had unsupported numbers or missing citations.
4. **Reproduce.** Log in as a curator (dev: Role `curator` in the UI sidebar) and ask the same
   question: the passages shown to the model and their scores appear under the answer.
5. **Metrics.** `curl.exe -s http://localhost:8000/metrics` (internal only):
   `kp_chat_requests_total` by domain, status and intent; `kp_chat_rejected_total` (rate limit,
   busy); `kp_llm_errors_total`; `kp_tool_calls_total{ok="false"}`.
6. **LLM down** (`llm_unavailable` errors): `docker compose logs llm`, then
   `docker compose restart llm` (loading the model takes about 20 s).
7. Turn a confirmed wrong answer into a gold case in `domains/<id>/evals/dev.jsonl`.
