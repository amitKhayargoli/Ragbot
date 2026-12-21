import json
import uuid
from types import SimpleNamespace
from typing import Any

import httpx

from ragbot.embeddings import EmbeddingResult
from ragbot.ingestion import _embed_page
from ragbot.query_embeddings import ActiveEmbeddingSet, build_embedding_client
from ragbot.settings import Settings


class StubStorage:
    def __init__(self, markdown: str) -> None:
        self._markdown = markdown
        self.requested: list[str] = []

    async def get_text(self, key: str) -> str:
        self.requested.append(key)
        return self._markdown


class RecordingClient:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    async def embed_documents(self, texts: list[str]) -> Any:
        self.batches.append(list(texts))
        return EmbeddingResult(
            model="qwen3-embedding:4b",
            dimensions=1024,
            embeddings=[[0.5] * 1024 for _ in texts],
        )


def page(markdown_key: str = "website/source/page.md") -> Any:
    return SimpleNamespace(
        id=uuid.uuid4(),
        snapshot_key=markdown_key,
        content_hash="b" * 64,
        title="Support",
        canonical_url="https://example.com/support",
    )


async def test_ingestion_embeds_chunks_through_the_active_set_client() -> None:
    markdown = "# Support\n" + " ".join(f"word{index}" for index in range(60))
    storage = StubStorage(markdown)
    client = RecordingClient()

    embedded = await _embed_page(storage, client, page())  # type: ignore[arg-type]

    assert storage.requested == ["website/source/page.md"]
    assert len(embedded.chunks) == len(embedded.embeddings)
    assert len(embedded.embeddings) == sum(len(batch) for batch in client.batches)
    assert all(len(vector) == 1024 for vector in embedded.embeddings)
    assert embedded.url == "https://example.com/support"


async def test_ingestion_client_comes_from_the_active_embedding_set() -> None:
    active = ActiveEmbeddingSet(
        id=uuid.uuid4(), provider="ollama", model="qwen3-embedding:4b", dimension=1024
    )
    settings = Settings(
        ollama_base_url="http://127.0.0.1:11434",
        ollama_embedding_model="qwen3-embedding:4b",
        embedding_dimension=1024,
        ollama_embedding_batch_size=8,
    )
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": [[0.1] * 1024]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = build_embedding_client(http, active, settings)
        assert client.model == active.model
        assert client.dimensions == active.dimension
        assert client.batch_size == 8
        await client.embed_query("hello")

    assert seen == [{"model": "qwen3-embedding:4b", "input": ["hello"], "dimensions": 1024}]
