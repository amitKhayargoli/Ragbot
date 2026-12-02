import json

import httpx
import pytest

from ragbot.embeddings import EmbeddingError, JinaEmbeddingService


def vector(value: float) -> list[float]:
    return [value] * 1024


@pytest.mark.asyncio
async def test_text_embeddings_use_omni_retrieval_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.url == "https://api.jina.ai/v1/embeddings"
        assert request.read()
        payload = json.loads(request.content)
        assert payload == {
            "model": "jina-embeddings-v5-omni-small",
            "task": "retrieval.passage",
            "dimensions": 1024,
            "normalized": True,
            "input": ["first chunk", "second chunk"],
        }
        return httpx.Response(
            200,
            json={
                "model": "jina-embeddings-v5-omni-small",
                "data": [
                    {"index": 1, "embedding": vector(0.2)},
                    {"index": 0, "embedding": vector(0.1)},
                ],
                "usage": {"total_tokens": 6},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = JinaEmbeddingService(
            client,
            api_key="test-key",
            endpoint="https://api.jina.ai/v1/embeddings",
            model="jina-embeddings-v5-omni-small",
            dimensions=1024,
        )
        result = await service.embed(["first chunk", "second chunk"], task="retrieval.passage")

    assert result.dimensions == 1024
    assert result.total_tokens == 6
    assert result.embeddings[0][0] == 0.1
    assert result.embeddings[1][0] == 0.2


@pytest.mark.asyncio
async def test_pdf_embedding_uses_typed_pdf_input() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["input"] == [{"pdf": "https://example.com/guide.pdf"}]
        return httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": vector(0.3)}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = JinaEmbeddingService(
            client,
            api_key="test-key",
            endpoint="https://api.jina.ai/v1/embeddings",
            model="jina-embeddings-v5-omni-small",
            dimensions=1024,
        )
        result = await service.embed(
            [{"pdf": "https://example.com/guide.pdf"}], task="retrieval.passage"
        )

    assert len(result.embeddings) == 1


@pytest.mark.asyncio
async def test_embedding_requires_api_key() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(500))
    async with httpx.AsyncClient(transport=transport) as client:
        service = JinaEmbeddingService(
            client,
            api_key=None,
            endpoint="https://api.jina.ai/v1/embeddings",
            model="jina-embeddings-v5-omni-small",
            dimensions=1024,
        )
        with pytest.raises(EmbeddingError, match="JINA_API_KEY") as error:
            await service.embed(["chunk"], task="retrieval.passage")
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_embedding_rejects_wrong_vector_dimensions() -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]},
        )
    )
    async with httpx.AsyncClient(transport=transport) as client:
        service = JinaEmbeddingService(
            client,
            api_key="test-key",
            endpoint="https://api.jina.ai/v1/embeddings",
            model="jina-embeddings-v5-omni-small",
            dimensions=1024,
        )
        with pytest.raises(EmbeddingError, match="unexpected dimensions"):
            await service.embed(["chunk"], task="retrieval.passage")


@pytest.mark.asyncio
async def test_embedding_retries_transient_provider_failure() -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": vector(0.4)}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = JinaEmbeddingService(
            client,
            api_key="test-key",
            endpoint="https://api.jina.ai/v1/embeddings",
            model="jina-embeddings-v5-omni-small",
            dimensions=1024,
        )
        result = await service.embed(["chunk"], task="retrieval.passage")

    assert attempts == 2
    assert result.embeddings[0][0] == 0.4
