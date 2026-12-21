import json
from collections.abc import Callable

import httpx
import pytest

from ragbot.embeddings import EmbeddingError, OllamaEmbeddingClient

BASE_URL = "http://127.0.0.1:11434"
MODEL = "qwen3-embedding:4b"


def vector(value: float = 0.1, size: int = 1024) -> list[float]:
    return [value] * size


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], *, batch_size: int = 16
) -> tuple[httpx.AsyncClient, OllamaEmbeddingClient]:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport)
    return http, OllamaEmbeddingClient(
        http,
        base_url=BASE_URL,
        model=MODEL,
        dimensions=1024,
        batch_size=batch_size,
    )


async def test_document_batch_returns_one_vector_per_input() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == f"{BASE_URL}/api/embed"
        assert request.headers["content-type"] == "application/json"
        payload = json.loads(request.content)
        assert payload == {
            "model": MODEL,
            "input": ["first chunk", "second chunk"],
            "dimensions": 1024,
        }
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "embeddings": [vector(0.1), vector(0.2)],
                "prompt_eval_count": 6,
            },
        )

    http, client = make_client(handler)
    async with http:
        result = await client.embed_documents(["first chunk", "second chunk"])

    assert result.model == MODEL
    assert result.dimensions == 1024
    assert result.total_tokens == 6
    assert len(result.embeddings) == 2
    assert all(len(item) == 1024 for item in result.embeddings)
    assert result.embeddings[0][0] == 0.1
    assert result.embeddings[1][0] == 0.2


async def test_documents_are_split_into_batches() -> None:
    batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        batches.append(payload["input"])
        return httpx.Response(
            200,
            json={"model": MODEL, "embeddings": [vector(0.5) for _ in payload["input"]]},
        )

    http, client = make_client(handler, batch_size=2)
    async with http:
        result = await client.embed_documents(["a", "b", "c"])

    assert batches == [["a", "b"], ["c"]]
    assert len(result.embeddings) == 3


async def test_query_embedding_uses_same_model_and_dimension() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == MODEL
        assert payload["dimensions"] == 1024
        assert payload["input"] == ["How do I cancel?"]
        return httpx.Response(200, json={"model": MODEL, "embeddings": [vector(0.7)]})

    http, client = make_client(handler)
    async with http:
        result = await client.embed_query("How do I cancel?")

    assert len(result) == 1024
    assert result[0] == 0.7


async def test_wrong_vector_dimensions_are_rejected() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]]})

    http, client = make_client(handler)
    async with http:
        with pytest.raises(EmbeddingError, match="unexpected dimensions"):
            await client.embed_documents(["chunk"])


async def test_response_count_mismatch_is_rejected() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [vector(0.1)]})

    http, client = make_client(handler)
    async with http:
        with pytest.raises(EmbeddingError, match="1 vectors for 2 inputs"):
            await client.embed_documents(["first", "second"])


async def test_empty_input_is_rejected_without_a_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:  # pragma: no cover - must not run
        raise AssertionError("Ollama must not be called for empty input")

    http, client = make_client(handler)
    async with http:
        with pytest.raises(EmbeddingError, match="empty"):
            await client.embed_documents(["chunk", "   "])
        with pytest.raises(EmbeddingError, match="cannot be empty"):
            await client.embed_query("  ")


async def test_transient_failure_is_retried() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"embeddings": [vector(0.4)]})

    http, client = make_client(handler)
    async with http:
        result = await client.embed_documents(["chunk"])

    assert attempts == 2
    assert result.embeddings[0][0] == 0.4


async def test_unreachable_ollama_reports_a_clear_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    http, client = make_client(handler)
    async with http:
        with pytest.raises(EmbeddingError, match="unreachable") as error:
            await client.embed_documents(["chunk"])

    assert error.value.status_code == 503


async def test_model_rejection_is_surfaced() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": f"model '{MODEL}' not found"})

    http, client = make_client(handler)
    async with http:
        with pytest.raises(EmbeddingError, match="not found") as error:
            await client.embed_documents(["chunk"])

    assert error.value.status_code == 502
