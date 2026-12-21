"""Rebuild invariants against a throwaway MySQL database.

These tests never touch the development database: each test creates its own
database, builds the schema from the models, and drops it afterwards. Ollama is
replaced by a stub client, so no live server is required.
"""

import os
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mysql_helpers import (
    OWNER_DATABASE_URL,
    async_url,
    create_database,
    drop_database,
    with_database,
)
from ragbot.database import (
    create_engine_for_url,
    database_session_scope,
)
from ragbot.embedding_rebuild import (
    ACTIVE,
    BUILDING,
    SUPERSEDED,
    cleanup_legacy_embeddings,
    rebuild_embeddings,
)
from ragbot.embeddings import EmbeddingError, EmbeddingResult
from ragbot.models import (
    Base,
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentVersion,
    EmbeddingSet,
    KnowledgeBase,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

NEW_MODEL = "qwen3-embedding:4b"
OLD_MODEL = "jina-embeddings-v5-omni-small"


class StubClient:
    """Stand-in for OllamaEmbeddingClient."""

    def __init__(
        self,
        *,
        model: str = NEW_MODEL,
        dimensions: int = 1024,
        batch_size: int = 2,
        fail_on_batch: int | None = None,
        on_batch: Callable[[int], object] | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self.batch_size = batch_size
        self._fail_on_batch = fail_on_batch
        self._on_batch = on_batch
        self.calls = 0

    async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        self.calls += 1
        if self._on_batch is not None:
            hook = self._on_batch(self.calls)
            if hook is not None:
                await hook  # type: ignore[misc]
        if self._fail_on_batch == self.calls:
            raise EmbeddingError("Ollama embeddings are unreachable at http://127.0.0.1:11434", 503)
        return EmbeddingResult(
            model=self.model,
            dimensions=self.dimensions,
            embeddings=[[float(index % 7) / 10] * self.dimensions for index, _ in enumerate(texts)],
            total_tokens=len(texts),
        )


@dataclass(frozen=True)
class Seeded:
    knowledge_base_id: uuid.UUID
    old_set_id: uuid.UUID
    chunk_ids: list[uuid.UUID]


@pytest.fixture
async def factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    database = f"ragbot_embed_test_{uuid.uuid4().hex[:10]}"
    await create_database(database)
    database_url = async_url(with_database(OWNER_DATABASE_URL, database))
    engine = create_engine_for_url(database_url)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(
                text(
                    "CREATE UNIQUE INDEX uq_embedding_sets_active "
                    "ON embedding_sets ((CASE WHEN status = 'active' THEN 1 ELSE NULL END))"
                )
            )
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        await drop_database(database)


async def seed(factory: async_sessionmaker[AsyncSession], *, chunk_count: int = 4) -> Seeded:
    knowledge_base_id = uuid.uuid4()
    old_set_id = uuid.uuid4()
    chunk_ids: list[uuid.UUID] = []
    async with database_session_scope(factory) as session:
        session.add(
            KnowledgeBase(
                id=knowledge_base_id,
                name="Rebuild test",
                description="",
                status="active",
                knowledge_version=0,
            )
        )
        await session.flush()
        document = Document(
            id=uuid.uuid4(),
            knowledge_base_id=knowledge_base_id,
            title="Guide",
            status="ready",
        )
        session.add(document)
        await session.flush()
        version = DocumentVersion(
            id=uuid.uuid4(),
            document_id=document.id,
            version=1,
            storage_key="website/source/page.md",
            file_hash="a" * 64,
            file_size=128,
            processing_status="ready",
        )
        session.add(version)
        await session.flush()
        session.add(
            EmbeddingSet(
                id=old_set_id,
                provider="jina",
                model=OLD_MODEL,
                dimension=1024,
                status=ACTIVE,
            )
        )
        await session.flush()
        for index in range(chunk_count):
            chunk = DocumentChunk(
                id=uuid.uuid4(),
                knowledge_base_id=knowledge_base_id,
                document_id=document.id,
                document_version_id=version.id,
                chunk_index=index,
                content=f"chunk number {index}",
                token_count=3,
                is_active=True,
            )
            session.add(chunk)
            await session.flush()
            chunk_ids.append(chunk.id)
            session.add(
                ChunkEmbedding(
                    chunk_id=chunk.id,
                    knowledge_base_id=knowledge_base_id,
                    embedding_set_id=old_set_id,
                    embedding=[0.01] * 1024,
                    is_active=True,
                )
            )
    return Seeded(knowledge_base_id=knowledge_base_id, old_set_id=old_set_id, chunk_ids=chunk_ids)


async def embedding_sets(factory: async_sessionmaker[AsyncSession]) -> list[EmbeddingSet]:
    async with database_session_scope(factory) as session:
        return list((await session.scalars(select(EmbeddingSet))).all())


async def embeddings(
    factory: async_sessionmaker[AsyncSession],
    embedding_set_id: uuid.UUID,
) -> list[ChunkEmbedding]:
    async with database_session_scope(factory) as session:
        return list(
            (
                await session.scalars(
                    select(ChunkEmbedding).where(
                        ChunkEmbedding.embedding_set_id == embedding_set_id
                    )
                )
            ).all()
        )


async def test_rebuild_creates_a_set_and_cuts_over_atomically(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)

    report = await rebuild_embeddings(factory, StubClient())  # type: ignore[arg-type]

    assert report.activated is True
    assert report.active_chunks == 4
    assert report.embedded_chunks == 4

    sets = {row.id: row for row in await embedding_sets(factory)}
    assert len(sets) == 2
    new_set = sets[report.embedding_set_id]
    assert (new_set.provider, new_set.model, new_set.dimension) == ("ollama", NEW_MODEL, 1024)
    assert new_set.status == ACTIVE
    assert sets[seeded.old_set_id].status == SUPERSEDED
    assert [row.status for row in sets.values()].count(ACTIVE) == 1

    old_rows = await embeddings(factory, seeded.old_set_id)
    new_rows = await embeddings(factory, report.embedding_set_id)
    assert len(old_rows) == 4, "existing chunks and their old vectors must be preserved"
    assert len(new_rows) == 4
    assert all(row.is_active is False for row in old_rows)
    assert all(row.is_active is True for row in new_rows)
    assert {row.chunk_id for row in new_rows} == set(seeded.chunk_ids)


async def test_failed_generation_keeps_the_previous_set_live(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)

    with pytest.raises(EmbeddingError):
        await rebuild_embeddings(factory, StubClient(fail_on_batch=2))  # type: ignore[arg-type]

    sets = {row.id: row for row in await embedding_sets(factory)}
    assert sets[seeded.old_set_id].status == ACTIVE
    assert [row.status for row in sets.values()].count(ACTIVE) == 1
    old_rows = await embeddings(factory, seeded.old_set_id)
    assert all(row.is_active is True for row in old_rows)
    pending = [row for row in sets.values() if row.id != seeded.old_set_id]
    assert pending and pending[0].status == BUILDING


async def test_interrupted_rebuild_resumes_without_duplicates(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)

    with pytest.raises(EmbeddingError):
        await rebuild_embeddings(factory, StubClient(batch_size=2, fail_on_batch=2))  # type: ignore[arg-type]

    sets = {row.id: row for row in await embedding_sets(factory)}
    pending_id = next(row.id for row in sets.values() if row.id != seeded.old_set_id)
    assert len(await embeddings(factory, pending_id)) == 2, "first batch should be kept"

    report = await rebuild_embeddings(factory, StubClient(batch_size=2))  # type: ignore[arg-type]

    assert report.reused_chunks == 2
    assert report.embedded_chunks == 2
    assert report.embedding_set_id == pending_id
    rows = await embeddings(factory, pending_id)
    assert len(rows) == 4, "resuming must not duplicate rows"


async def test_cutover_is_refused_when_a_chunk_is_not_covered(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)
    extra_knowledge_base_id = seeded.knowledge_base_id

    inserted = False

    async def add_late_chunk() -> None:
        # Sorted before the pagination cursor, so the running rebuild never sees it.
        nonlocal inserted
        if inserted:
            return
        inserted = True
        async with database_session_scope(factory) as session:
            version_id = await session.scalar(select(DocumentVersion.id).limit(1))
            session.add(
                DocumentChunk(
                    id=uuid.UUID(int=1),
                    knowledge_base_id=extra_knowledge_base_id,
                    document_id=await session.scalar(select(Document.id).limit(1)),
                    document_version_id=version_id,
                    chunk_index=99,
                    content="late chunk",
                    token_count=2,
                    is_active=True,
                )
            )

    class LateChunkClient(StubClient):
        async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
            await add_late_chunk()
            return await super().embed_documents(texts)

    with pytest.raises(RuntimeError, match="Refusing to activate"):
        await rebuild_embeddings(factory, LateChunkClient(batch_size=1))  # type: ignore[arg-type]

    sets = {row.id: row for row in await embedding_sets(factory)}
    assert sets[seeded.old_set_id].status == ACTIVE


async def test_legacy_cleanup_requires_an_active_target_and_deletes_only_after_cutover(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)
    report = await rebuild_embeddings(factory, StubClient())  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="not active"):
        await cleanup_legacy_embeddings(factory, keep_embedding_set_id=seeded.old_set_id)

    removed = await cleanup_legacy_embeddings(
        factory, keep_embedding_set_id=report.embedding_set_id
    )

    assert removed == 4
    assert await embeddings(factory, seeded.old_set_id) == []
    assert len(await embeddings(factory, report.embedding_set_id)) == 4


async def test_cleanup_flag_runs_only_after_a_successful_cutover(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    seeded = await seed(factory)

    with pytest.raises(EmbeddingError):
        await rebuild_embeddings(
            factory,
            StubClient(fail_on_batch=1),  # type: ignore[arg-type]
            cleanup_legacy=True,
        )
    assert len(await embeddings(factory, seeded.old_set_id)) == 4

    report = await rebuild_embeddings(factory, StubClient(), cleanup_legacy=True)  # type: ignore[arg-type]
    assert report.cleaned_rows == 4
    assert await embeddings(factory, seeded.old_set_id) == []


async def test_active_chunk_count_matches_embedding_rows_after_rebuild(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    await seed(factory)
    report = await rebuild_embeddings(factory, StubClient())  # type: ignore[arg-type]

    async with database_session_scope(factory) as session:
        active_chunks = await session.scalar(
            select(func.count()).select_from(DocumentChunk).where(DocumentChunk.is_active.is_(True))
        )
        covered = await session.scalar(
            select(func.count())
            .select_from(ChunkEmbedding)
            .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
            .where(
                ChunkEmbedding.embedding_set_id == report.embedding_set_id,
                DocumentChunk.is_active.is_(True),
            )
        )
    assert active_chunks == covered
