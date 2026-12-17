"""The OpenAI-compatible client: request shape and error mapping (no server needed)."""

from typing import Any

import httpx
import pytest

from knowledge_platform.contracts import LLMError
from knowledge_platform.generation.llm import OpenAICompatibleLLM


def reply(content: str, finish: str = "stop") -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}


def fake_post(monkeypatch: pytest.MonkeyPatch, response: httpx.Response) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    def post(self: httpx.Client, url: str, *, json: dict[str, Any]) -> httpx.Response:
        sent.append(json)
        response.request = httpx.Request("POST", url)
        return response

    monkeypatch.setattr(httpx.Client, "post", post)
    return sent


def test_sends_system_prompt_and_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = fake_post(monkeypatch, httpx.Response(200, json=reply('{"a": 1}')))
    schema = {"type": "object"}

    text = OpenAICompatibleLLM().complete(
        "be brief", [{"role": "user", "content": "hi"}], json_schema=schema
    )

    assert text == '{"a": 1}'
    [body] = sent
    assert body["messages"][0] == {"role": "system", "content": "be brief"}
    assert body["response_format"]["json_schema"]["schema"] == schema
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="boom"),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, json=reply("{", finish="length")),
    ],
)
def test_failures_become_llm_errors(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response
) -> None:
    fake_post(monkeypatch, response)

    with pytest.raises(LLMError):
        OpenAICompatibleLLM().complete("s", [{"role": "user", "content": "hi"}])


def test_unreachable_server_is_an_llm_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def post(self: httpx.Client, url: str, **_: Any) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx.Client, "post", post)

    with pytest.raises(LLMError):
        OpenAICompatibleLLM().complete("s", [{"role": "user", "content": "hi"}])
