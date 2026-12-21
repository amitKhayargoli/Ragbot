"""Retrieval against a throwaway database with mocked Ollama embeddings.

Each test gets its own database, so development data is never touched and no
live Ollama server is required.
"""

import json
import math
import os
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mysql_helpers import (
    OWNER_DATABASE_URL,
    async_url,
    create_database,
    drop_database,
    with_database,
)
from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.embeddings import EmbeddingError
from ragbot.models import (
    Base,
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentVersion,
    EmbeddingSet,
    KnowledgeBase,
)
from ragbot.retrieval import RetrievalError, retrieve
from ragbot.settings import Settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

MODEL = "qwen3-embedding:4b"
DIMENSION = 1024


def vector_with_similarity(similarity: float) -> list[float]:
    """A 1024-dimensional vector whose cosine similarity to e0 is `similarity`."""
    vector = [0.0] * DIMENSION
    vector[0] = similarity
    vector[1] = math.sqrt(max(0.0, 1.0 - similarity**2))
    return vector


def question_client(vector: Sequence[float] | None = None) -> httpx.AsyncClient:
    payload_vector = list(vector) if vector is not None else vector_with_similarity(1.0)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == MODEL
        assert body["dimensions"] == DIMENSION
        return httpx.Response(200, json={"embeddings": [payload_vector]})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def failing_client() -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "ollama_base_url": "http://127.0.0.1:11434",
        "ollama_embedding_model": MODEL,
        "embedding_dimension": DIMENSION,
        "retrieval_result_count": 6,
        "retrieval_relevance_threshold": 0.0,
        "retrieval_max_question_length": 2000,
        "retrieval_max_context_characters": 6000,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@dataclass
class Sandbox:
    factory: async_sessionmaker[AsyncSession]
    knowledge_base_id: uuid.UUID
    other_knowledge_base_id: uuid.UUID
    active_set_id: uuid.UUID
    superseded_set_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    versions: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)

    async def create_document(
        self,
        *,
        knowledge_base_id: uuid.UUID | None = None,
        title: str = "Return policy",
        status: str = "ready",
    ) -> uuid.UUID:
        async with database_session_scope(self.factory) as session:
            document = Document(
                id=uuid.uuid4(),
                knowledge_base_id=knowledge_base_id or self.knowledge_base_id,
                title=title,
                source_url=None,
                status=status,
            )
            session.add(document)
            await session.flush()
            version = DocumentVersion(
                id=uuid.uuid4(),
                document_id=document.id,
                version=1,
                storage_key="website/source/page.md",
                file_hash="c" * 64,
                file_size=512,
                processing_status="ready",
            )
            session.add(version)
            await session.flush()
            self.versions[document.id] = version.id
            return document.id

    async def add_chunk(
        self,
        *,
        content: str,
        similarity: float,
        chunk_index: int = 0,
        knowledge_base_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        embedding_set_id: uuid.UUID | None = None,
        chunk_active: bool = True,
        embedding_active: bool = True,
    ) -> uuid.UUID:
        target_document = document_id or self.document_id
        async with database_session_scope(self.factory) as session:
            chunk = DocumentChunk(
                id=uuid.uuid4(),
                knowledge_base_id=knowledge_base_id or self.knowledge_base_id,
                document_id=target_document,
                document_version_id=self.versions[target_document],
                chunk_index=chunk_index,
                content=content,
                token_count=len(content.split()),
                is_active=chunk_active,
            )
            session.add(chunk)
            await session.flush()
            session.add(
                ChunkEmbedding(
                    chunk_id=chunk.id,
                    knowledge_base_id=knowledge_base_id or self.knowledge_base_id,
                    embedding_set_id=embedding_set_id or self.active_set_id,
                    embedding=vector_with_similarity(similarity),
                    is_active=embedding_active,
                )
            )
            return chunk.id


@pytest.fixture
async def sandbox() -> AsyncIterator[Sandbox]:
    database = f"ragbot_retrieval_test_{uuid.uuid4().hex[:10]}"
    await create_database(database)
    engine = create_engine_for_url(async_url(with_database(OWNER_DATABASE_URL, database)))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(
                text(
                    "CREATE UNIQUE INDEX uq_embedding_sets_active "
                    "ON embedding_sets ((CASE WHEN status = 'active' THEN 1 ELSE NULL END))"
                )
            )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        box = Sandbox(
            factory=factory,
            knowledge_base_id=uuid.uuid4(),
            other_knowledge_base_id=uuid.uuid4(),
            active_set_id=uuid.uuid4(),
            superseded_set_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            document_version_id=uuid.uuid4(),
        )
        async with database_session_scope(factory) as session:
            session.add_all(
                [
                    KnowledgeBase(
                        id=box.knowledge_base_id,
                        name="Primary",
                        description="",
                        status="active",
                        knowledge_version=0,
                    ),
                    KnowledgeBase(
                        id=box.other_knowledge_base_id,
                        name="Other",
                        description="",
                        status="active",
                        knowledge_version=0,
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    EmbeddingSet(
                        id=box.active_set_id,
                        provider="ollama",
                        model=MODEL,
                        dimension=DIMENSION,
                        status="active",
                    ),
                    EmbeddingSet(
                        id=box.superseded_set_id,
                        provider="jina",
                        model="jina-embeddings-v5-omni-small",
                        dimension=DIMENSION,
                        status="superseded",
                    ),
                ]
            )
            await session.flush()
            document = Document(
                id=box.document_id,
                knowledge_base_id=box.knowledge_base_id,
                title="Return policy",
                source_url="https://example.com/returns",
                canonical_url="https://example.com/returns",
                status="ready",
            )
            session.add(document)
            await session.flush()
            version = DocumentVersion(
                id=box.document_version_id,
                document_id=document.id,
                version=1,
                storage_key="website/source/returns.md",
                file_hash="c" * 64,
                file_size=512,
                processing_status="ready",
            )
            session.add(version)
        box.versions[box.document_id] = box.document_version_id
        yield box
    finally:
        await engine.dispose()
        await drop_database(database)


async def run_retrieve(
    sandbox: Sandbox,
    *,
    question: str = "how do refunds work",
    knowledge_base_id: uuid.UUID | None = None,
    client: httpx.AsyncClient | None = None,
    **kwargs: object,
) -> list[object]:
    http = client or question_client()
    try:
        async with sandbox.factory() as session:
            return await retrieve(
                session,
                knowledge_base_id=knowledge_base_id or sandbox.knowledge_base_id,
                question=question,
                http_client=http,
                **kwargs,  # type: ignore[arg-type]
            )
    finally:
        await http.aclose()


async def test_results_are_ordered_by_cosine_distance(sandbox: Sandbox) -> None:
    for index, (content, similarity) in enumerate(
        [("far away", 0.5), ("closest match", 0.99), ("middle match", 0.8)]
    ):
        await sandbox.add_chunk(content=content, similarity=similarity, chunk_index=index)

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == [  # type: ignore[attr-defined]
        "closest match",
        "middle match",
        "far away",
    ]
    distances = [item.distance for item in results]  # type: ignore[attr-defined]
    assert distances == sorted(distances)
    assert results[0].document_title == "Return policy"  # type: ignore[attr-defined]
    assert results[0].source_url == "https://example.com/returns"  # type: ignore[attr-defined]


async def test_only_the_requested_knowledge_base_is_searched(sandbox: Sandbox) -> None:
    other_document = await sandbox.create_document(
        knowledge_base_id=sandbox.other_knowledge_base_id, title="Other site"
    )
    await sandbox.add_chunk(content="primary answer", similarity=0.6)
    await sandbox.add_chunk(
        content="answer from another knowledge base",
        similarity=1.0,
        knowledge_base_id=sandbox.other_knowledge_base_id,
        document_id=other_document,
    )

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == ["primary answer"]  # type: ignore[attr-defined]

    other_results = await run_retrieve(sandbox, knowledge_base_id=sandbox.other_knowledge_base_id)
    assert [item.content for item in other_results] == [  # type: ignore[attr-defined]
        "answer from another knowledge base"
    ]


async def test_inactive_chunks_are_excluded(sandbox: Sandbox) -> None:
    await sandbox.add_chunk(content="retired chunk", similarity=1.0, chunk_active=False)
    await sandbox.add_chunk(content="live chunk", similarity=0.7, chunk_index=1)

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == ["live chunk"]  # type: ignore[attr-defined]


async def test_inactive_embeddings_are_excluded(sandbox: Sandbox) -> None:
    await sandbox.add_chunk(content="stale vector", similarity=1.0, embedding_active=False)
    await sandbox.add_chunk(content="fresh vector", similarity=0.7, chunk_index=1)

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == ["fresh vector"]  # type: ignore[attr-defined]


async def test_only_the_active_embedding_set_is_used(sandbox: Sandbox) -> None:
    # The chunk has a perfect match in the superseded Jina set and a weaker
    # match in the active Ollama set; only the Ollama vector may be used.
    chunk_id = await sandbox.add_chunk(content="dual vector chunk", similarity=0.55)
    async with database_session_scope(sandbox.factory) as session:
        session.add(
            ChunkEmbedding(
                chunk_id=chunk_id,
                knowledge_base_id=sandbox.knowledge_base_id,
                embedding_set_id=sandbox.superseded_set_id,
                embedding=vector_with_similarity(1.0),
                is_active=True,
            )
        )
    await sandbox.add_chunk(content="only active vector", similarity=0.9, chunk_index=1)

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == [  # type: ignore[attr-defined]
        "only active vector",
        "dual vector chunk",
    ]
    assert all(item.distance > 0.05 for item in results)  # type: ignore[attr-defined]


async def test_documents_that_are_not_ready_are_excluded(sandbox: Sandbox) -> None:
    indexing_document = await sandbox.create_document(status="processing", title="Indexing")
    await sandbox.add_chunk(
        content="indexing document", similarity=1.0, document_id=indexing_document
    )
    await sandbox.add_chunk(content="ready document", similarity=0.6, chunk_index=1)

    results = await run_retrieve(sandbox)

    assert [item.content for item in results] == ["ready document"]  # type: ignore[attr-defined]


async def test_relevance_threshold_filters_weak_matches(sandbox: Sandbox) -> None:
    await sandbox.add_chunk(content="strong match", similarity=0.9)
    await sandbox.add_chunk(content="weak match", similarity=0.3, chunk_index=1)

    strict = await run_retrieve(sandbox, relevance_threshold=0.5)
    loose = await run_retrieve(sandbox, relevance_threshold=0.2)

    assert [item.content for item in strict] == ["strong match"]  # type: ignore[attr-defined]
    assert [item.content for item in loose] == [  # type: ignore[attr-defined]
        "strong match",
        "weak match",
    ]
    assert await run_retrieve(sandbox, relevance_threshold=0.95) == []


async def test_ties_are_ordered_deterministically(sandbox: Sandbox) -> None:
    first = await sandbox.add_chunk(content="first tie", similarity=0.8, chunk_index=1)
    second = await sandbox.add_chunk(content="second tie", similarity=0.8, chunk_index=0)

    runs = [[item.chunk_id for item in await run_retrieve(sandbox)] for _ in range(3)]  # type: ignore[attr-defined]

    assert runs[0] == runs[1] == runs[2]
    assert runs[0] == [second, first], "equal distances fall back to chunk_index"


async def test_result_count_is_bounded(sandbox: Sandbox) -> None:
    for index in range(5):
        await sandbox.add_chunk(
            content=f"chunk {index}", similarity=0.9 - index * 0.01, chunk_index=index
        )

    results = await run_retrieve(sandbox, limit=2)

    assert len(results) == 2
    assert [item.content for item in results] == ["chunk 0", "chunk 1"]  # type: ignore[attr-defined]


async def test_total_context_size_is_bounded(sandbox: Sandbox) -> None:
    for index in range(3):
        await sandbox.add_chunk(content="x" * 15, similarity=0.9 - index * 0.01, chunk_index=index)

    results = await run_retrieve(
        sandbox, settings=make_settings(retrieval_max_context_characters=20)
    )

    assert len(results) == 1
    assert sum(len(item.content) for item in results) <= 20  # type: ignore[attr-defined]


async def test_empty_or_oversized_questions_are_rejected(sandbox: Sandbox) -> None:
    with pytest.raises(RetrievalError, match="cannot be empty"):
        await run_retrieve(sandbox, question="   ")

    with pytest.raises(RetrievalError, match="too long"):
        await run_retrieve(sandbox, question="q" * 2001)

    with pytest.raises(RetrievalError, match="must be at least 1"):
        await run_retrieve(sandbox, limit=0)

    with pytest.raises(RetrievalError, match="between 0 and 1"):
        await run_retrieve(sandbox, relevance_threshold=1.5)


async def test_embedding_failures_surface_as_clear_errors(sandbox: Sandbox) -> None:
    await sandbox.add_chunk(content="unreachable", similarity=0.9)

    with pytest.raises(EmbeddingError, match="unreachable") as error:
        await run_retrieve(sandbox, client=failing_client())

    assert error.value.status_code == 503


async def test_no_relevant_chunks_returns_an_empty_list(sandbox: Sandbox) -> None:
    assert await run_retrieve(sandbox) == []


async def test_missing_active_set_is_reported(sandbox: Sandbox) -> None:
    async with database_session_scope(sandbox.factory) as session:
        active = await session.get(EmbeddingSet, sandbox.active_set_id)
        assert active is not None
        active.status = "superseded"

    with pytest.raises(EmbeddingError, match="No embedding set is active"):
        await run_retrieve(sandbox)


async def test_specific_pricing_question_retrieves_the_named_plan(sandbox: Sandbox) -> None:
    await sandbox.add_chunk(
        content="The Zephyr plan costs $42 per month and includes 7 seats.",
        similarity=1.0,
    )
    await sandbox.add_chunk(
        content="Generic pricing overview for all plans.",
        similarity=0.0,
        chunk_index=1,
    )
    seen_inputs: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen_inputs.extend(body["input"])
        # The subject-preserving query matches the Zephyr chunk; the old generic
        # rewrite ("What plans, prices, ...") would match the generic chunk instead.
        vector = (
            vector_with_similarity(1.0)
            if any("zephyr" in text.lower() for text in body["input"])
            else vector_with_similarity(0.0)
        )
        return httpx.Response(200, json={"embeddings": [vector]})

    for question in (
        "Zephyr plan cost",
        "How much does the Zephyr plan cost and how many seats are included?",
    ):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            results = await run_retrieve(sandbox, question=question, client=client)
        assert [item.content for item in results] == [  # type: ignore[attr-defined]
            "The Zephyr plan costs $42 per month and includes 7 seats."
        ]

    assert seen_inputs == [
        "Zephyr plan cost",
        "How much does the Zephyr plan cost and how many seats are included?",
    ]
