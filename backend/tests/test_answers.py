import asyncio
import json

import httpx
import pytest

from ragbot.answers import (
    AnswerError,
    OllamaAnswerClient,
    native_base_url,
    reasoning_enabled,
)
from ragbot.prompt import ChatMessage
from ragbot.settings import Settings

MODEL = "qwen3.5:4b-q4_K_M"
MESSAGES = [
    ChatMessage(role="system", content="You answer questions about the site."),
    ChatMessage(role="user", content="Hello"),
]


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "llm_base_url": "http://127.0.0.1:11434/v1",
        "llm_model": MODEL,
        "llm_context_length": 4096,
        "llm_timeout_seconds": 5.0,
        "llm_keep_alive": "-1",
        "llm_reasoning_effort": "none",
        "llm_api_key": "ollama",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def event(text: str, *, done: bool = False, thinking: str | None = None) -> bytes:
    message: dict[str, object] = {"role": "assistant", "content": text}
    if thinking is not None:
        message["thinking"] = thinking
    payload = json.dumps({"model": MODEL, "message": message, "done": done}, ensure_ascii=False)
    return payload.encode("utf-8") + b"\n"


async def stream(
    chunks: list[bytes],
    *,
    settings: Settings | None = None,
    temperature: float = 0.2,
    max_output_tokens: int = 64,
    seen: list[httpx.Request] | None = None,
    handler: object | None = None,
) -> list[str]:
    async def body():
        for item in chunks:
            yield item

    def default_handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, content=body())

    transport = httpx.MockTransport(handler or default_handler)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport) as http:
        client = OllamaAnswerClient(http, settings or make_settings())
        return [
            piece
            async for piece in client.stream_answer(
                MESSAGES, temperature=temperature, max_output_tokens=max_output_tokens
            )
        ]


def test_native_endpoint_is_derived_from_the_openai_shaped_base_url() -> None:
    assert native_base_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434"
    assert native_base_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    client = OllamaAnswerClient(httpx.AsyncClient(), make_settings())
    assert client.endpoint == "http://127.0.0.1:11434/api/chat"


def test_reasoning_flag_follows_configuration() -> None:
    assert reasoning_enabled("none") is False
    assert reasoning_enabled("") is False
    assert reasoning_enabled("high") is True


async def test_request_uses_the_configured_answer_model_and_options() -> None:
    seen: list[httpx.Request] = []

    await stream([event("Hi", done=True)], seen=seen, temperature=0.35, max_output_tokens=128)

    body = json.loads(seen[0].content)
    assert seen[0].url.path.endswith("/api/chat")
    assert body["model"] == MODEL
    assert body["stream"] is True
    assert body["think"] is False
    assert body["keep_alive"] == "-1m"
    assert body["options"] == {"temperature": 0.35, "num_predict": 128, "num_ctx": 4096}
    assert body["messages"] == [
        {"role": "system", "content": "You answer questions about the site."},
        {"role": "user", "content": "Hello"},
    ]


async def test_reasoning_can_be_enabled_for_the_request() -> None:
    seen: list[httpx.Request] = []

    await stream(
        [event("Hi", done=True)],
        settings=make_settings(llm_reasoning_effort="high"),
        seen=seen,
    )

    assert json.loads(seen[0].content)["think"] is True


async def test_keep_alive_is_omitted_when_not_configured() -> None:
    seen: list[httpx.Request] = []

    await stream([event("Hi", done=True)], settings=make_settings(llm_keep_alive=""), seen=seen)

    assert "keep_alive" not in json.loads(seen[0].content)


async def test_tokens_are_yielded_in_order() -> None:
    pieces = await stream(
        [event("Hello"), event(" there"), event(", friend"), event("", done=True)]
    )

    assert pieces == ["Hello", " there", ", friend"]


async def test_one_event_split_across_network_chunks_parses() -> None:
    payload = event("Hello")
    pieces = await stream([payload[:12], payload[12:30], payload[30:], event("", done=True)])

    assert "".join(pieces) == "Hello"


async def test_multiple_events_in_one_network_chunk_parse() -> None:
    pieces = await stream([event("Hello") + event(" world") + event("", done=True)])

    assert "".join(pieces) == "Hello world"


async def test_utf8_split_across_network_chunks_parses() -> None:
    payload = event("日本語")
    cut = payload.index("日".encode()) + 1

    pieces = await stream([payload[:cut], payload[cut:], event("", done=True)])

    assert "".join(pieces) == "日本語"


async def test_blank_keep_alive_lines_are_ignored() -> None:
    pieces = await stream([b"\n", event("Hi"), b"\n\n", event("", done=True)])

    assert "".join(pieces) == "Hi"


async def test_final_event_without_a_trailing_newline_is_handled() -> None:
    pieces = await stream([event("Hi"), event("", done=True)[:-1]])

    assert "".join(pieces) == "Hi"


async def test_reasoning_content_is_not_yielded() -> None:
    pieces = await stream(
        [
            event("", thinking="Thinking about the question"),
            event("Answer", thinking="Still thinking"),
            event("", done=True),
        ]
    )

    assert "".join(pieces) == "Answer"


async def test_empty_answer_raises_a_typed_error() -> None:
    with pytest.raises(AnswerError) as error:
        await stream([event("", done=True)])

    assert error.value.category == "empty_answer"
    assert error.value.status_code == 502


async def test_malformed_json_raises_a_typed_error() -> None:
    with pytest.raises(AnswerError) as error:
        await stream([b"{not json}\n"])

    assert error.value.category == "invalid_response"


async def test_unexpected_event_structure_raises_a_typed_error() -> None:
    with pytest.raises(AnswerError) as error:
        await stream([b'{"unexpected": true}\n'])

    assert error.value.category == "invalid_response"


async def test_stream_without_completion_raises_a_typed_error() -> None:
    with pytest.raises(AnswerError) as error:
        await stream([event("partial")])

    assert error.value.category == "invalid_response"


async def test_upstream_error_event_raises_a_typed_error() -> None:
    with pytest.raises(AnswerError) as error:
        await stream([b'{"error": "model not found"}\n'])

    assert error.value.category == "upstream_rejection"


async def test_upstream_http_failure_raises_a_typed_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(AnswerError) as error:
        await stream([], handler=handler)

    assert error.value.category == "upstream_rejection"
    assert "boom" not in str(error.value)


async def test_connection_failure_raises_a_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(AnswerError) as error:
        await stream([], handler=handler)

    assert error.value.category == "connection"
    assert error.value.status_code == 503
    assert "127.0.0.1" not in str(error.value)


async def test_timeout_raises_a_typed_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(AnswerError) as error:
        await stream([], handler=handler)

    assert error.value.category == "timeout"
    assert error.value.status_code == 504


class TrackedStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes], on_close) -> None:
        self._chunks = chunks
        self._on_close = on_close

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        self._on_close()


async def test_consumer_cancellation_closes_the_upstream_stream() -> None:
    closed = asyncio.Event()

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, stream=TrackedStream([event("Hello"), event(" again")], closed.set)
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = OllamaAnswerClient(http, make_settings())
        streamer = client.stream_answer(MESSAGES, temperature=0.2, max_output_tokens=32)
        assert await streamer.__anext__() == "Hello"
        await streamer.aclose()

    assert closed.is_set()


async def test_errors_do_not_leak_prompt_or_upstream_details() -> None:
    async def body():
        yield b"<html>nope</html>\n"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body())

    with pytest.raises(AnswerError) as error:
        await stream([], handler=handler)

    message = str(error.value)
    assert "Hello" not in message
    assert "<html>" not in message
