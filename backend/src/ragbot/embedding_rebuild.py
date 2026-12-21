"""Rebuild every active chunk embedding with the configured Ollama model.

The rebuild is resumable: rows are upserted per batch, so an interrupted run
continues from where it stopped without duplicating or deleting anything. The
cutover that makes the new embedding set live happens in one transaction and
only after every active chunk is covered.
"""

import argparse
import asyncio
import json
import sys
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.embeddings import OllamaEmbeddingClient
from ragbot.models import ChunkEmbedding, DocumentChunk, EmbeddingSet
from ragbot.query_embeddings import PROVIDER
from ragbot.settings import Settings, get_settings

ACTIVE = "active"
BUILDING = "building"
SUPERSEDED = "superseded"
CHUNK_PAGE_SIZE = 200
SUPPORTED_DIMENSION = 1024

ProgressCallback = Callable[[str], None]


@dataclass(frozen=True)
class RebuildReport:
    embedding_set_id: uuid.UUID
    provider: str
    model: str
    dimension: int
    active_chunks: int
    embedded_chunks: int
    reused_chunks: int
    activated: bool
    cleaned_rows: int

    def as_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["embedding_set_id"] = str(self.embedding_set_id)
        return payload


async def ensure_embedding_set(
    session: AsyncSession,
    *,
    provider: str,
    model: str,
    dimension: int,
) -> uuid.UUID:
    """Return the id of the matching set, creating it as ``building`` if needed."""
    existing = await session.scalar(
        select(EmbeddingSet).where(
            EmbeddingSet.provider == provider,
            EmbeddingSet.model == model,
            EmbeddingSet.dimension == dimension,
        )
    )
    if existing is not None:
        return existing.id
    created = EmbeddingSet(
        provider=provider,
        model=model,
        dimension=dimension,
        status=BUILDING,
    )
    session.add(created)
    await session.flush()
    return created.id


async def _count_active_chunks(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(DocumentChunk).where(DocumentChunk.is_active.is_(True))
        )
        or 0
    )


async def _chunk_page(
    session: AsyncSession,
    after: uuid.UUID | None,
    limit: int,
) -> Sequence[tuple[uuid.UUID, uuid.UUID, str]]:
    statement = select(
        DocumentChunk.id,
        DocumentChunk.knowledge_base_id,
        DocumentChunk.content,
    ).where(DocumentChunk.is_active.is_(True))
    if after is not None:
        statement = statement.where(DocumentChunk.id > after)
    rows = await session.execute(statement.order_by(DocumentChunk.id).limit(limit))
    return [(row.id, row.knowledge_base_id, row.content) for row in rows]


async def _embedded_chunk_ids(
    session: AsyncSession,
    embedding_set_id: uuid.UUID,
    chunk_ids: Sequence[uuid.UUID],
) -> set[uuid.UUID]:
    if not chunk_ids:
        return set()
    rows = await session.scalars(
        select(ChunkEmbedding.chunk_id).where(
            ChunkEmbedding.embedding_set_id == embedding_set_id,
            ChunkEmbedding.chunk_id.in_(chunk_ids),
        )
    )
    return set(rows)


async def _store_embeddings(
    factory: async_sessionmaker[AsyncSession],
    embedding_set_id: uuid.UUID,
    rows: Sequence[tuple[uuid.UUID, uuid.UUID, list[float]]],
    *,
    is_active: bool,
) -> None:
    if not rows:
        return
    async with database_session_scope(factory) as session:
        statement = insert(ChunkEmbedding).values(
            [
                {
                    "chunk_id": chunk_id,
                    "knowledge_base_id": knowledge_base_id,
                    "embedding_set_id": embedding_set_id,
                    "embedding": vector,
                    "is_active": is_active,
                }
                for chunk_id, knowledge_base_id, vector in rows
            ]
        )
        statement = statement.on_duplicate_key_update(
            embedding=statement.inserted.embedding,
            is_active=statement.inserted.is_active,
        )
        await session.execute(statement)


async def _verify_coverage(
    factory: async_sessionmaker[AsyncSession],
    embedding_set_id: uuid.UUID,
) -> tuple[int, int]:
    async with database_session_scope(factory) as session:
        total = await _count_active_chunks(session)
        covered = int(
            await session.scalar(
                select(func.count())
                .select_from(ChunkEmbedding)
                .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
                .where(
                    ChunkEmbedding.embedding_set_id == embedding_set_id,
                    DocumentChunk.is_active.is_(True),
                )
            )
            or 0
        )
    return total, covered


async def _activate(
    factory: async_sessionmaker[AsyncSession],
    embedding_set_id: uuid.UUID,
) -> None:
    """Flip the active set and its chunk embeddings in a single transaction."""
    async with database_session_scope(factory) as session:
        previous = (
            await session.scalars(
                select(EmbeddingSet).where(
                    EmbeddingSet.status == ACTIVE,
                    EmbeddingSet.id != embedding_set_id,
                )
            )
        ).all()
        for row in previous:
            row.status = SUPERSEDED
        await session.flush()
        target = await session.get(EmbeddingSet, embedding_set_id)
        if target is None:
            raise RuntimeError(f"Embedding set {embedding_set_id} disappeared before cutover.")
        target.status = ACTIVE
        await session.execute(
            update(ChunkEmbedding)
            .where(ChunkEmbedding.embedding_set_id == embedding_set_id)
            .values(is_active=True)
        )
        await session.execute(
            update(ChunkEmbedding)
            .where(ChunkEmbedding.embedding_set_id != embedding_set_id)
            .values(is_active=False)
        )


async def cleanup_legacy_embeddings(
    factory: async_sessionmaker[AsyncSession],
    *,
    keep_embedding_set_id: uuid.UUID,
) -> int:
    """Delete vectors from every superseded set. Run only after a good cutover."""
    async with database_session_scope(factory) as session:
        live = await session.get(EmbeddingSet, keep_embedding_set_id)
        if live is None or live.status != ACTIVE:
            raise RuntimeError(
                "Refusing to delete legacy embeddings: the target embedding set is not active."
            )
        result = await session.execute(
            delete(ChunkEmbedding).where(ChunkEmbedding.embedding_set_id != keep_embedding_set_id)
        )
        return int(getattr(result, "rowcount", 0) or 0)


async def rebuild_embeddings(
    factory: async_sessionmaker[AsyncSession],
    client: OllamaEmbeddingClient,
    *,
    cutover: bool = True,
    cleanup_legacy: bool = False,
    dry_run: bool = False,
    page_size: int = CHUNK_PAGE_SIZE,
    progress: ProgressCallback | None = None,
) -> RebuildReport:
    provider = PROVIDER
    model = client.model
    dimension = client.dimensions
    if dimension != SUPPORTED_DIMENSION:
        raise ValueError(
            f"document_chunks stores {SUPPORTED_DIMENSION}-dimensional vectors, "
            f"the client is configured for {dimension}."
        )

    async with database_session_scope(factory) as session:
        embedding_set_id = await ensure_embedding_set(
            session, provider=provider, model=model, dimension=dimension
        )
        target_status = await session.scalar(
            select(EmbeddingSet.status).where(EmbeddingSet.id == embedding_set_id)
        )
        total_active = await _count_active_chunks(session)
    already_active = target_status == ACTIVE

    if dry_run:
        async with database_session_scope(factory) as session:
            existing = int(
                await session.scalar(
                    select(func.count())
                    .select_from(ChunkEmbedding)
                    .where(ChunkEmbedding.embedding_set_id == embedding_set_id)
                )
                or 0
            )
        return RebuildReport(
            embedding_set_id=embedding_set_id,
            provider=provider,
            model=model,
            dimension=dimension,
            active_chunks=total_active,
            embedded_chunks=existing,
            reused_chunks=0,
            activated=False,
            cleaned_rows=0,
        )

    embedded = 0
    reused = 0
    after: uuid.UUID | None = None
    batch_size = client.batch_size
    while True:
        async with database_session_scope(factory) as session:
            page = await _chunk_page(session, after, page_size)
            embedded_ids = await _embedded_chunk_ids(
                session, embedding_set_id, [chunk_id for chunk_id, _, _ in page]
            )
        if not page:
            break
        after = page[-1][0]
        pending = [row for row in page if row[0] not in embedded_ids]
        reused += len(page) - len(pending)
        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            result = await client.embed_documents([content for _, _, content in batch])
            await _store_embeddings(
                factory,
                embedding_set_id,
                [
                    (chunk_id, knowledge_base_id, vector)
                    for (chunk_id, knowledge_base_id, _), vector in zip(
                        batch, result.embeddings, strict=True
                    )
                ],
                is_active=already_active,
            )
            embedded += len(batch)
            if progress is not None:
                progress(
                    f"embedded {embedded} chunk(s) ({embedded + reused}/{total_active} covered)"
                )

    total, covered = await _verify_coverage(factory, embedding_set_id)
    if covered != total:
        raise RuntimeError(
            f"Refusing to activate: {covered} of {total} active chunks have an "
            f"embedding for set {embedding_set_id}."
        )

    activated = False
    if cutover:
        await _activate(factory, embedding_set_id)
        activated = True
        if progress is not None:
            progress(f"activated embedding set {embedding_set_id} ({model}, {dimension}d)")

    cleaned = 0
    if cleanup_legacy and activated:
        cleaned = await cleanup_legacy_embeddings(factory, keep_embedding_set_id=embedding_set_id)
        if progress is not None:
            progress(f"removed {cleaned} legacy embedding row(s)")

    return RebuildReport(
        embedding_set_id=embedding_set_id,
        provider=provider,
        model=model,
        dimension=dimension,
        active_chunks=total,
        embedded_chunks=embedded,
        reused_chunks=reused,
        activated=activated,
        cleaned_rows=cleaned,
    )


def _build_client(http: httpx.AsyncClient, settings: Settings) -> OllamaEmbeddingClient:
    return OllamaEmbeddingClient(
        http,
        base_url=settings.ollama_base_url,
        model=settings.ollama_embedding_model,
        dimensions=settings.embedding_dimension,
        batch_size=settings.ollama_embedding_batch_size,
    )


async def _run(args: argparse.Namespace) -> RebuildReport:
    settings = get_settings()
    engine = create_engine_for_url(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with httpx.AsyncClient(timeout=settings.ollama_embedding_timeout_seconds) as http:
            client = _build_client(http, settings)
            return await rebuild_embeddings(
                factory,
                client,
                cutover=not args.no_cutover,
                cleanup_legacy=args.cleanup_legacy,
                dry_run=args.dry_run,
                progress=None if args.quiet else _print_progress,
            )
    finally:
        await engine.dispose()


def _print_progress(message: str) -> None:
    print(message, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ragbot.embedding_rebuild",
        description="Rebuild active chunk embeddings with the configured Ollama model.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be embedded without calling Ollama or writing rows.",
    )
    parser.add_argument(
        "--no-cutover",
        action="store_true",
        help="Embed and validate, but leave the currently active embedding set live.",
    )
    parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="After a successful cutover, delete vectors belonging to superseded sets.",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print the final report.")
    args = parser.parse_args(argv)
    try:
        report = asyncio.run(_run(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"rebuild failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report.as_dict(), indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "RebuildReport",
    "cleanup_legacy_embeddings",
    "ensure_embedding_set",
    "rebuild_embeddings",
    "main",
]
