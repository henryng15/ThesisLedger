"""LLM gateway: local Ollama first, Anthropic as the fallback.

Ollama is free but slow — a single classification measured 78–520 seconds on
CPU. When it does not answer inside `LLM_TIMEOUT_SECONDS`, this module retries
the same prompt against the Anthropic API so a request completes in seconds
instead of stalling.

Both backends are asked for JSON and return raw text; the callers keep their
own parsers, so a verdict is validated identically whichever model produced it.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

import httpx
from django.conf import settings

from apps.core.ollama import ollama_headers

logger = logging.getLogger(__name__)


class LLMUnavailable(RuntimeError):
    """Every configured backend failed."""


def _messages_from_prompt(prompt_value) -> tuple[str, list[dict[str, str]]]:
    """Split a rendered LangChain prompt into (system, chat messages)."""
    system_parts: list[str] = []
    chat: list[dict[str, str]] = []

    for message in prompt_value.to_messages():
        role = getattr(message, "type", "human")
        content = message.content if isinstance(message.content, str) else str(message.content)
        if role == "system":
            system_parts.append(content)
        else:
            chat.append({"role": "assistant" if role == "ai" else "user", "content": content})

    return "\n\n".join(system_parts), chat


def _call_ollama(system: str, chat: list[dict[str, str]], timeout: float) -> str:
    messages = ([{"role": "system", "content": system}] if system else []) + chat
    response = httpx.post(
        f"{settings.OLLAMA_URL}/api/chat",
        json={
            "model": settings.OLLAMA_MODEL,
            "messages": messages,
            "format": "json",
            "stream": False,
            # Greedy, seeded decoding: the same claim and passages must get the
            # same verdict, or neither the cache nor the eval numbers mean much.
            "options": {"temperature": settings.OLLAMA_TEMPERATURE, "seed": settings.OLLAMA_SEED},
        },
        headers=ollama_headers(),
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def _call_anthropic(
    system: str,
    chat: list[dict[str, str]],
    schema: Optional[dict],
    model: Optional[str] = None,
    timeout: Optional[float] = None,
) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=timeout)

    kwargs: dict[str, Any] = {
        "model": model or settings.ANTHROPIC_MODEL,
        "max_tokens": 4096,
        "messages": chat,
        # The fallback exists to be fast, so keep reasoning shallow. Thinking
        # stays at its default (on) — disabling it is what causes stray
        # <thinking> tags to leak into the response text.
        "output_config": {"effort": "low"},
    }
    if system:
        kwargs["system"] = system
    if schema:
        kwargs["output_config"]["format"] = {"type": "json_schema", "schema": schema}

    message = client.messages.create(**kwargs)

    if message.stop_reason == "refusal":
        raise LLMUnavailable("Anthropic declined the request")

    return "".join(block.text for block in message.content if block.type == "text")


def complete_json_anthropic(
    prompt_value,
    *,
    schema: Optional[dict] = None,
    model: Optional[str] = None,
    timeout: Optional[float] = None,
) -> str:
    """Run a rendered prompt on Anthropic only, with no local fallback.

    Claim extraction uses this rather than complete_json: the step is short,
    interactive and user-facing, and on CPU the local 3B model needs minutes
    per thesis. A silent switch of model would also make the step's behaviour
    depend on whether Ollama happened to be up.

    Raises:
        LLMUnavailable: no API key configured, or the call failed. The caller
            surfaces that; nothing is substituted for the claims.
    """
    if not settings.ANTHROPIC_API_KEY:
        raise LLMUnavailable(
            "ANTHROPIC_API_KEY is not set, so claim extraction cannot run. "
            "Put the key in the environment (see .env.example)."
        )

    system, chat = _messages_from_prompt(prompt_value)
    try:
        return _call_anthropic(system, chat, schema, model=model, timeout=timeout)
    except LLMUnavailable:
        raise
    except Exception as exc:
        raise LLMUnavailable(f"{type(exc).__name__}: {exc}") from exc


def complete_json(prompt_value, *, schema: Optional[dict] = None) -> tuple[str, str]:
    """Run a rendered prompt and return (raw_text, backend_name).

    Tries Ollama, then Anthropic. Raises LLMUnavailable when neither answers.
    """
    system, chat = _messages_from_prompt(prompt_value)
    timeout = settings.LLM_TIMEOUT_SECONDS

    try:
        return _call_ollama(system, chat, timeout), "ollama"
    except httpx.TimeoutException:
        reason = f"no response in {timeout:g}s"
    except Exception as exc:  # connection refused, 5xx, malformed payload
        reason = f"{type(exc).__name__}: {exc}"

    if not settings.ANTHROPIC_API_KEY:
        raise LLMUnavailable(f"Ollama failed ({reason}) and no ANTHROPIC_API_KEY is set")

    logger.warning("Ollama failed (%s); falling back to %s", reason, settings.ANTHROPIC_MODEL)

    try:
        return _call_anthropic(system, chat, schema), "anthropic"
    except LLMUnavailable:
        raise
    except Exception as exc:
        raise LLMUnavailable(f"Ollama failed ({reason}); Anthropic failed: {exc}") from exc


def json_or_empty(raw: str) -> dict:
    """Parse a backend reply, returning {} rather than raising."""
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
