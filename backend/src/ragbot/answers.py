"""Streaming answers from the local Ollama chat endpoint.

Protocol: Ollama's native ``POST /api/chat`` with ``"stream": true``. The native
endpoint is used instead of the OpenAI-compatible one because it exposes
``keep_alive``, ``think`` and ``options.num_predict`` directly, and because it
reports reasoning separately from the visible answer.

``LLM_BASE_URL`` may keep an OpenAI-style ``/v1`` suffix; it is stripped before
``/api/chat`` is appended, so the setting stays a single source of truth.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal, TypeAlias

import httpx

from ragbot.prompt import ChatMessage
from ragbot.settings import Settings, get_settings

AnswerErrorCategory: TypeAlias = Literal[
    "connection",
    "timeout",
    "invalid_response",
    "empty_answer",
    "upstream_rejection",
    "cancelled",
]

REASONING_OFF_VALUES = {"", "none", "off", "false", "0"}


class AnswerError(Exception):
    """A safe, typed failure from the answer model.

    The message never contains prompt text, retrieved chunks, or raw upstream
    bodies; the original exception is attached with ``raise ... from``.
    """

    def __init__(
        self,
        message: str,
        *,
        category: AnswerErrorCategory,
        status_code: int = 502,
    ) -> None:
        super().__init__(message)
        self.safe_message = message
        self.category = category
        self.status_code = status_code


def native_base_url(base_url: str) -> str:
    """Turn ``http://host:11434/v1`` into ``http://host:11434``."""
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/v1"):
        cleaned = cleaned[: -len("/v1")]
    return cleaned


def _normalized_keep_alive(value: str) -> str | None:
    """Ollama rejects a bare number such as ``-1``; it needs a duration unit."""
    stripped = (value or "").strip()
    if not stripped:
        return None
    if re.fullmatch(r"[+-]?\d+", stripped):
        return f"{stripped}m"
    return stripped


def reasoning_enabled(reasoning_effort: str) -> bool:
    return (reasoning_effort or "").strip().lower() not in REASONING_OFF_VALUES


class OllamaAnswerClient:
    """Streams visible answer text from the local Ollama chat model."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings | None = None,
    ) -> None:
        self._client = client
        self._settings = settings or get_settings()
        self._base_url = native_base_url(self._settings.llm_base_url)

    @property
    def endpoint(self) -> str:
        return f"{self._base_url}/api/chat"

    def request_body(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float,
        max_output_tokens: int,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "stream": True,
            "think": reasoning_enabled(self._settings.llm_reasoning_effort),
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
                "num_ctx": self._settings.llm_context_length,
            },
        }
        keep_alive = _normalized_keep_alive(self._settings.llm_keep_alive)
        if keep_alive is not None:
            body["keep_alive"] = keep_alive
        return body

    async def stream_answer(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float,
        max_output_tokens: int,
    ) -> AsyncIterator[str]:
        body = self.request_body(
            messages,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        produced = False
        completed = False
        try:
            async with self._client.stream(
                "POST",
                self.endpoint,
                json=body,
                timeout=self._settings.llm_timeout_seconds,
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise AnswerError(
                        "The answer model rejected the request.",
                        category="upstream_rejection",
                    )
                buffer = b""
                async for chunk in response.aiter_bytes():
                    buffer += chunk
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        text, done = _parse_event(line)
                        if text:
                            produced = True
                            yield text
                        if done:
                            completed = True
                            break
                    if completed:
                        break
                if not completed and buffer.strip():
                    text, done = _parse_event(buffer)
                    if text:
                        produced = True
                        yield text
                    completed = done
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except httpx.TimeoutException as exc:
            raise AnswerError(
                "The answer model did not respond in time.",
                category="timeout",
                status_code=504,
            ) from exc
        except httpx.TransportError as exc:
            raise AnswerError(
                "The answer model is unreachable.",
                category="connection",
                status_code=503,
            ) from exc
        except httpx.HTTPError as exc:
            raise AnswerError(
                "The answer model could not be reached.",
                category="connection",
                status_code=503,
            ) from exc

        if not completed:
            raise AnswerError(
                "The answer stream ended before the answer was complete.",
                category="invalid_response",
            )
        if not produced:
            raise AnswerError(
                "The answer model returned no visible text.",
                category="empty_answer",
            )


def _parse_event(line: bytes) -> tuple[str, bool]:
    """Return (visible text, done) for one newline-delimited event."""
    stripped = line.strip()
    if not stripped:
        return "", False
    try:
        payload = json.loads(stripped)
    except ValueError as exc:
        raise AnswerError(
            "The answer model returned an unreadable response.",
            category="invalid_response",
        ) from exc
    if not isinstance(payload, dict):
        raise AnswerError(
            "The answer model returned an unexpected event.",
            category="invalid_response",
        )
    if payload.get("error"):
        raise AnswerError(
            "The answer model rejected the request.",
            category="upstream_rejection",
        )
    message = payload.get("message")
    done = payload.get("done")
    if message is None and done is None:
        raise AnswerError(
            "The answer model returned an unexpected event.",
            category="invalid_response",
        )
    if message is not None and not isinstance(message, dict):
        raise AnswerError(
            "The answer model returned an unexpected event.",
            category="invalid_response",
        )
    text = ""
    if isinstance(message, dict):
        content = message.get("content")
        if content is None:
            text = ""
        elif isinstance(content, str):
            text = content
        else:
            raise AnswerError(
                "The answer model returned an unexpected event.",
                category="invalid_response",
            )
    return text, done is True
