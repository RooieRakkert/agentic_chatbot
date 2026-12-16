"""LLM client plugins, chosen with KP_LLM (ADR-012).

- `openai_compatible` (default): any server with the OpenAI chat completions API. We run an
  open-weight model locally with llama.cpp (docker compose service `llm`).
- `anthropic`: Anthropic Claude through the official SDK.
"""

import logging
from collections.abc import Sequence
from typing import Any

import anthropic
import httpx
from anthropic.types.beta import (
    BetaAssistantMessageParam,
    BetaMessageParam,
    BetaOutputConfigParam,
    BetaUserMessageParam,
)

from knowledge_platform.config import get_settings
from knowledge_platform.contracts import LLMClient, LLMError, Message
from knowledge_platform.domains.plugins import Registry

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
            response = self._client.beta.messages.create(
                model=self.model_name,
                max_tokens=16000,
                system=system,
                messages=[_message(m) for m in messages],
                output_config=output_config,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"LLM provider unreachable: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"LLM provider error {exc.status_code}: {exc.message}") from exc
        if response.stop_reason == "refusal":
            raise LLMError("the model declined to answer")
        if response.stop_reason == "max_tokens":
            raise LLMError("the answer was cut off (max_tokens)")
        return "".join(block.text for block in response.content if block.type == "text")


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
            response = httpx.post(self._url, json=body, timeout=self._timeout)
            response.raise_for_status()
            reply = response.json()
            choice = reply["choices"][0]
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
