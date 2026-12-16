"""LLM client plugins, chosen with KP_LLM (ADR-012). First implementation: Anthropic Claude."""

from collections.abc import Sequence
from typing import Any

import anthropic
from anthropic.types.beta import (
    BetaAssistantMessageParam,
    BetaMessageParam,
    BetaOutputConfigParam,
    BetaUserMessageParam,
)

from knowledge_platform.config import get_settings
from knowledge_platform.contracts import LLMClient, LLMError, Message
from knowledge_platform.domains.plugins import Registry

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


llms: Registry[LLMClient] = Registry("llm")
llms.register("anthropic", AnthropicLLM)
