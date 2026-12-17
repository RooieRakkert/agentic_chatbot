"""Test doubles shared by unit and integration tests."""

import json
from collections.abc import Callable, Sequence
from typing import Any

from knowledge_platform.contracts import LLMError, Message


class ScriptedLLM:
    """An LLMClient whose reply is a function of the prompt. Records every call.

    The agent's understanding step (recognised by its JSON schema) gets `intent` and a
    standalone question from `rewrite` (default: the latest message unchanged); those calls
    are recorded in `understand_calls`. The structured step gets `plan` (`plan_calls`); all
    others are recorded in `calls`."""

    model_name = "scripted"

    def __init__(self, reply: Callable[[str, str], dict[str, Any]] | None = None) -> None:
        self.reply = reply or (lambda system, user: answered("No answer.", []))
        self.calls: list[tuple[str, str]] = []
        self.understand_calls: list[str] = []
        self.intent = "question"
        self.rewrite: Callable[[str], str] | None = None
        self.plan: dict[str, Any] = {}  # the structured step's reply (default: "none")
        self.plan_calls: list[tuple[str, str]] = []
        self.down = False

    def complete(
        self,
        system: str,
        messages: Sequence[Message],
        *,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        user = messages[-1]["content"]
        if self.down:
            raise LLMError("provider unreachable (test)")
        if json_schema and "intent" in json_schema["properties"]:
            self.understand_calls.append(user)
            latest = user.rsplit("Latest message: ", 1)[-1]
            rewritten = self.rewrite(user) if self.rewrite else latest
            return json.dumps({"intent": self.intent, "standalone_question": rewritten})
        if json_schema and "action" in json_schema["properties"]:
            self.plan_calls.append((system, user))
            empty = {"calculator": "", "inputs": [], "sql": "", "clarification_question": ""}
            return json.dumps({"action": "none", **empty, **self.plan})
        self.calls.append((system, user))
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
