"""Test doubles shared by unit and integration tests."""

import json
from collections.abc import Callable, Sequence
from typing import Any

from knowledge_platform.contracts import LLMError, Message


class ScriptedLLM:
    """An LLMClient whose reply is a function of the prompt. Records every call."""

    model_name = "scripted"

    def __init__(self, reply: Callable[[str, str], dict[str, Any]] | None = None) -> None:
        self.reply = reply or (lambda system, user: answered("No answer.", []))
        self.calls: list[tuple[str, str]] = []
        self.down = False

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        user = messages[-1]["content"]
        self.calls.append((system, user))
        if self.down:
            raise LLMError("provider unreachable (test)")
        return json.dumps(self.reply(system, user))


def answered(text: str, cited: list[str]) -> dict[str, Any]:
    return {
        "status": "answered",
        "answer": text,
        "cited_evidence": cited,
        "clarification_question": "",
        "abstention_reason": "",
    }


def abstained(reason: str) -> dict[str, Any]:
    return {
        "status": "abstained",
        "answer": "",
        "cited_evidence": [],
        "clarification_question": "",
        "abstention_reason": reason,
    }
