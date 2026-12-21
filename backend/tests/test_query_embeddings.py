import json
import uuid

import httpx
import pytest

from ragbot.embeddings import EmbeddingError
from ragbot.models import EmbeddingSet
from ragbot.query_embeddings import (
    ActiveEmbeddingSet,
    embed_question,
    load_active_embedding_set,
    validate_active_embedding_set,
)
from ragbot.settings import Settings

MODEL = "qwen3-embedding:4b"


def settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "ollama_base_url": "http://127.0.0.1:11434",
        "ollama_embedding_model": MODEL,
        "embedding_dimension": 1024,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def active_set(**overrides: object) -> ActiveEmbeddingSet:
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "provider": "ollama",
        "model": MODEL,
        "dimension": 1024,
    }
    values.update(overrides)
    return ActiveEmbeddingSet(**values)  # type: ignore[arg-type]


class StubSession:
    def __init__(self, row: EmbeddingSet | None) -> None:
        self._row = row

    async def scalar(self, *_: object, **__: object) -> EmbeddingSet | None:
        return self._row


def stored_set(**overrides: object) -> EmbeddingSet:
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "provider": "ollama",
        "model": MODEL,
        "dimension": 1024,
        "status": "active",
    }
    values.update(overrides)
    return EmbeddingSet(**values)  # type: ignore[arg-type]


async def test_missing_active_set_is_reported() -> None:
    with pytest.raises(EmbeddingError, match="No embedding set is active") as error:
        await load_active_embedding_set(StubSession(None))  # type: ignore[arg-type]
    assert error.value.status_code == 503


async def test_legacy_provider_is_rejected() -> None:
    with pytest.raises(EmbeddingError, match="provider 'jina'"):
        validate_active_embedding_set(active_set(provider="jina"), settings())


async def test_configured_model_must_match_the_active_set() -> None:
    with pytest.raises(EmbeddingError, match="OLLAMA_EMBEDDING_MODEL") as error:
        validate_active_embedding_set(active_set(model="jina-embeddings-v5-omni-small"), settings())
    assert error.value.status_code == 503


async def test_configured_dimension_must_match_the_active_set() -> None:
    with pytest.raises(EmbeddingError, match="EMBEDDING_DIMENSION"):
        validate_active_embedding_set(active_set(dimension=768), settings())


async def test_question_uses_the_active_model_and_dimension() -> None:
    requests: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        return httpx.Response(200, json={"embeddings": [[0.25] * 1024]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        vector = await embed_question(
            StubSession(stored_set()),  # type: ignore[arg-type]
            "Where is my invoice?",
            client=http,
            settings=settings(),
        )

    assert requests == [{"model": MODEL, "input": ["Where is my invoice?"], "dimensions": 1024}]
    assert len(vector) == 1024


async def test_question_with_wrong_dimension_fails() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(EmbeddingError, match="unexpected dimensions"):
            await embed_question(
                StubSession(stored_set()),  # type: ignore[arg-type]
                "hello",
                client=http,
                settings=settings(),
            )


async def test_question_embedding_requires_a_matching_active_set() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(500))
    ) as http:
        with pytest.raises(EmbeddingError, match="No embedding set is active"):
            await embed_question(
                StubSession(None),  # type: ignore[arg-type]
                "hello",
                client=http,
                settings=settings(),
            )
