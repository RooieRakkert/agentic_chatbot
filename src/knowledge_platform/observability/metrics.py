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
LLM_ERRORS = Counter("kp_llm_errors_total", "Chat turns that failed on the model provider")
CITATIONS = Histogram(
    "kp_answer_citations", "Citations per answered turn", ["domain"], buckets=(0, 1, 2, 3, 5, 8)
)
