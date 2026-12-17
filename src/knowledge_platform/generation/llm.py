"""LLM client plugins, chosen with KP_LLM (ADR-012).

- `openai_compatible` (default): any server with the OpenAI chat completions API. We run an
  open-weight model locally with llama.cpp (docker compose service `llm`).
- `anthropic`: Anthropic Claude through the official SDK.
"""

import logging
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import anthropic
import httpx
from anthropic.types.beta import (
    BetaAssistantMessageParam,
    BetaMessageParam,
    BetaOutputConfigParam,
    BetaUserMessageParam,
)
from opentelemetry.trace import Span

from knowledge_platform.config import get_settings
from knowledge_platform.contracts import LLMClient, LLMError, Message
from knowledge_platform.domains.plugins import Registry
from knowledge_platform.observability.metrics import LLM_LATENCY, LLM_TOKENS
from knowledge_platform.observability.tracing import span

log = logging.getLogger(__name__)

# On a safety decline, the API re-runs the request on a fallback model it picks itself.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLM:
    def __init__(self) -> None:
        settings = get_settings()
        self.model_name = settings.llm_model
        self._effort = settings.llm_effort
        key = settings.anthropic_api_key
        self._client = (
            anthropic.Anthropic(
                api_key=key.get_secret_value(),
                # Explicit, so a stray ANTHROPIC_BASE_URL in the environment is never used.
                base_url=settings.anthropic_base_url,
                timeout=settings.llm_timeout_seconds,
            )
            if key
            else None
        )

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        if self._client is None:
            raise LLMError("no LLM API key configured (set KP_ANTHROPIC_API_KEY)")
        output_config: BetaOutputConfigParam = {"effort": self._effort}  # type: ignore[typeddict-item]
        if json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        try:
            with _model_call(self.model_name) as current:
                response = self._client.beta.messages.create(
                    model=self.model_name,
                    max_tokens=16000,
                    system=system,
                    messages=[_message(m) for m in messages],
                    output_config=output_config,
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                )
                _usage(current, self.model_name, response.usage.input_tokens, "input")
                _usage(current, self.model_name, response.usage.output_tokens, "output")
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"LLM provider unreachable: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"LLM provider error {exc.status_code}: {exc.message}") from exc
        if response.stop_reason == "refusal":
            raise LLMError("the model declined to answer")
        if response.stop_reason == "max_tokens":
            raise LLMError("the answer was cut off (max_tokens)")
        return "".join(block.text for block in response.content if block.type == "text")


@contextmanager
def _model_call(model: str) -> Iterator[Span]:
    started = time.perf_counter()
    try:
        with span("llm.complete", **{"gen_ai.request.model": model}) as current:
            yield current
    finally:
        LLM_LATENCY.labels(model).observe(time.perf_counter() - started)


def _usage(current: Span, model: str, tokens: object, kind: str) -> None:
    """Token count on the trace span and the Prometheus counter, when the provider gives it."""
    if isinstance(tokens, int):
        current.set_attribute(f"gen_ai.usage.{kind}_tokens", tokens)
        LLM_TOKENS.labels(model, kind).inc(tokens)


def _message(message: Message) -> BetaMessageParam:
    if message["role"] == "user":
        return BetaUserMessageParam(role="user", content=message["content"])
    return BetaAssistantMessageParam(role="assistant", content=message["content"])


class OpenAICompatibleLLM:
    """Chat completions over HTTP, with the answer constrained to the JSON schema."""

    def __init__(self) -> None:
        settings = get_settings()
        self.model_name = settings.llm_model
        self._url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        self._timeout = settings.llm_timeout_seconds
        self._temperature = settings.llm_temperature
        self._max_tokens = settings.llm_max_tokens
        self._thinking = settings.llm_thinking
        # One client for the process: it keeps the connection open between calls instead of
        # connecting again for every request.
        self._http = httpx.Client(timeout=self._timeout)

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": system}, *messages],
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
            # Honoured by chat templates with a reasoning mode (Gemma 4, Qwen 3).
            "chat_template_kwargs": {"enable_thinking": self._thinking},
        }
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": json_schema, "strict": True},
            }
        try:
            with _model_call(self.model_name) as current:
                response = self._http.post(self._url, json=body)
                response.raise_for_status()
                reply = response.json()
                choice = reply["choices"][0]
                usage = reply.get("usage") or {}
                _usage(current, self.model_name, usage.get("prompt_tokens"), "input")
                _usage(current, self.model_name, usage.get("completion_tokens"), "output")
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM server error at {self._url}: {exc}") from exc
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMError(f"unexpected LLM server reply: {exc}") from exc
        log.info("llm usage: %s", reply.get("usage"))
        if choice.get("finish_reason") == "length":
            raise LLMError("the answer was cut off (max_tokens)")
        return str(choice["message"]["content"])


llms: Registry[LLMClient] = Registry("llm")
llms.register("openai_compatible", OpenAICompatibleLLM)
llms.register("anthropic", AnthropicLLM)
