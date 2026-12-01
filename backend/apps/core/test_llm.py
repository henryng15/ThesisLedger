"""Tests for the Ollama → Anthropic fallback gateway.

Both backends are stubbed. The point is to prove *which* backend answered
under each failure mode, not to exercise either provider.
"""

import httpx
import pytest
from django.test import override_settings
from langchain_core.prompts import ChatPromptTemplate

from apps.core import llm as llm_module
from apps.core.llm import LLMUnavailable, complete_json

PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You reply with JSON."),
    ("human", "Question: {q}"),
])


def render(q="how many?"):
    return PROMPT.invoke({"q": q})


class FakeAnthropicMessage:
    def __init__(self, text, stop_reason="end_turn"):
        block = type("Block", (), {"type": "text", "text": text})()
        self.content = [block]
        self.stop_reason = stop_reason


@pytest.fixture
def anthropic_spy(monkeypatch):
    """Replace the Anthropic call and record how it was invoked."""
    calls = []

    def fake(system, chat, schema):
        calls.append({"system": system, "chat": chat, "schema": schema})
        return '{"answer": "from-anthropic"}'

    monkeypatch.setattr(llm_module, "_call_anthropic", fake)
    return calls


def test_ollama_answers_and_anthropic_is_never_called(monkeypatch, anthropic_spy):
    monkeypatch.setattr(
        llm_module, "_call_ollama", lambda *a: '{"answer": "from-ollama"}'
    )

    raw, backend = complete_json(render())

    assert backend == "ollama"
    assert raw == '{"answer": "from-ollama"}'
    # Paying for a fallback that was not needed is the failure this guards.
    assert anthropic_spy == []


@override_settings(ANTHROPIC_API_KEY="sk-test", LLM_TIMEOUT_SECONDS=30)
def test_ollama_timeout_falls_back_to_anthropic(monkeypatch, anthropic_spy):
    def timeout(*_args):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(llm_module, "_call_ollama", timeout)

    raw, backend = complete_json(render(), schema={"type": "object"})

    assert backend == "anthropic"
    assert raw == '{"answer": "from-anthropic"}'
    assert len(anthropic_spy) == 1
    # The fallback must see the same prompt, not a rebuilt one.
    assert anthropic_spy[0]["system"] == "You reply with JSON."
    assert anthropic_spy[0]["chat"] == [
        {"role": "user", "content": "Question: how many?"}
    ]
    assert anthropic_spy[0]["schema"] == {"type": "object"}


@override_settings(ANTHROPIC_API_KEY="sk-test")
def test_ollama_connection_error_also_falls_back(monkeypatch, anthropic_spy):
    def refused(*_args):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(llm_module, "_call_ollama", refused)

    _raw, backend = complete_json(render())

    assert backend == "anthropic"


@override_settings(ANTHROPIC_API_KEY="")
def test_no_api_key_raises_instead_of_silently_degrading(monkeypatch):
    def timeout(*_args):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(llm_module, "_call_ollama", timeout)

    with pytest.raises(LLMUnavailable, match="no ANTHROPIC_API_KEY"):
        complete_json(render())


@override_settings(ANTHROPIC_API_KEY="sk-test")
def test_both_backends_failing_reports_both_reasons(monkeypatch):
    def timeout(*_args):
        raise httpx.ReadTimeout("timed out")

    def boom(*_args):
        raise RuntimeError("overloaded")

    monkeypatch.setattr(llm_module, "_call_ollama", timeout)
    monkeypatch.setattr(llm_module, "_call_anthropic", boom)

    with pytest.raises(LLMUnavailable) as exc:
        complete_json(render())

    assert "Ollama failed" in str(exc.value)
    assert "overloaded" in str(exc.value)


@override_settings(ANTHROPIC_API_KEY="sk-test", ANTHROPIC_MODEL="claude-opus-5")
def test_anthropic_request_shape(monkeypatch):
    """The real _call_anthropic, with only the SDK client stubbed."""
    captured = {}

    class FakeMessages:
        def create(self, **kwargs):
            captured.update(kwargs)
            return FakeAnthropicMessage('{"ok": true}')

    class FakeClient:
        def __init__(self, api_key=None, timeout=None):
            captured["api_key"] = api_key
            captured["client_timeout"] = timeout
            self.messages = FakeMessages()

    import anthropic

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(
        llm_module, "_call_ollama", lambda *a: (_ for _ in ()).throw(httpx.ReadTimeout("x"))
    )

    raw, backend = complete_json(render(), schema={"type": "object"})

    assert backend == "anthropic"
    assert raw == '{"ok": true}'
    assert captured["model"] == "claude-opus-5"
    assert captured["api_key"] == "sk-test"
    assert captured["system"] == "You reply with JSON."
    assert captured["output_config"]["format"]["type"] == "json_schema"


@override_settings(ANTHROPIC_API_KEY="sk-test")
def test_anthropic_refusal_is_not_returned_as_an_answer(monkeypatch):
    class FakeMessages:
        def create(self, **kwargs):
            return FakeAnthropicMessage("", stop_reason="refusal")

    class FakeClient:
        def __init__(self, api_key=None):
            self.messages = FakeMessages()

    import anthropic

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr(
        llm_module, "_call_ollama", lambda *a: (_ for _ in ()).throw(httpx.ReadTimeout("x"))
    )

    with pytest.raises(LLMUnavailable):
        complete_json(render())
