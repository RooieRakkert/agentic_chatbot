"""Prometheus metrics, labelled by domain (blueprint §17.2). Served on /metrics, which the
reverse proxy does not expose."""

from prometheus_client import Counter, Gauge, Histogram

CHAT_REQUESTS = Counter(
    "kp_chat_requests_total", "Chat turns by outcome", ["domain", "status", "intent"]
)
CHAT_LATENCY = Histogram(
    "kp_chat_latency_seconds",
    "Time to answer one chat turn",
    ["domain"],
    buckets=(0.5, 1, 2, 3, 5, 8, 13, 20, 30, 60, 120),
)
CHAT_REJECTED = Counter("kp_chat_rejected_total", "Chat turns refused", ["reason"])
CHATS_IN_FLIGHT = Gauge("kp_chats_in_flight", "Chat turns being answered now")
TOOL_CALLS = Counter("kp_tool_calls_total", "Agent tool calls", ["domain", "tool", "ok"])
LLM_LATENCY = Histogram(
    "kp_llm_call_seconds",
    "One model call",
    ["model"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
LLM_TOKENS = Counter("kp_llm_tokens_total", "Model tokens", ["model", "kind"])
LLM_ERRORS = Counter("kp_llm_errors_total", "Chat turns that failed on the model provider")
HTTP_REQUESTS = Counter(
    "kp_http_requests_total", "API requests by route and status code", ["route", "status"]
)
HTTP_LATENCY = Histogram(
    "kp_http_latency_seconds",
    "API request duration",
    ["route"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120),
)
RETRIEVAL_STAGE = Histogram(
    "kp_retrieval_stage_seconds",
    "Duration of one retrieval stage",
    ["stage"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
)
RETRIEVAL_EMPTY = Counter("kp_retrieval_empty_total", "Searches that found no evidence", ["domain"])
CITATIONS = Histogram(
    "kp_answer_citations", "Citations per answered turn", ["domain"], buckets=(0, 1, 2, 3, 5, 8)
)
