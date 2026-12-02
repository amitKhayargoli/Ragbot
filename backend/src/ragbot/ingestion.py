import asyncio
import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ragbot.chunking import TextChunk, chunk_markdown
from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.embeddings import JinaEmbeddingService
from ragbot.models import (
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentVersion,
    EmbeddingSet,
    KnowledgeBase,
    WebsiteCrawlRun,
    WebsiteSource,
    WebsiteSourcePage,
)
from ragbot.settings import get_settings
from ragbot.storage import TextStorage
from ragbot.website_ingestion import ScrapedPage, WebsiteIngestionService


@dataclass(frozen=True)
class EmbeddedPage:
    page_id: uuid.UUID
    title: str
    url: str
    storage_key: str
    content_hash: str
    markdown_size: int
    chunks: list[TextChunk]
    embeddings: list[list[float]]


def _factory(url: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_engine_for_url(url)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _mark_failed(
    factory: async_sessionmaker[AsyncSession],
    run_id: uuid.UUID,
    message: str,
) -> None:
    async with database_session_scope(factory) as session:
        run = await session.get(WebsiteCrawlRun, run_id)
        if run is None or run.status == "completed":
            return
        run.status = "failed"
        run.error = message[:4000]
        run.completed_at = datetime.now(UTC)
        source = await session.get(WebsiteSource, run.website_source_id)
        if source is not None:
            source.status = "failed"
            source.last_error = message[:4000]


async def discover_run(run_id: uuid.UUID) -> None:
    settings = get_settings()
    engine, factory = _factory(settings.database_url)
    storage = TextStorage(settings)
    try:
        async with database_session_scope(factory) as session:
            run = await session.get(WebsiteCrawlRun, run_id)
            if run is None or run.status == "completed":
                return
            source = await session.get(WebsiteSource, run.website_source_id)
            if source is None:
                raise RuntimeError("Website source not found.")
            run.status = "processing"
            run.started_at = datetime.now(UTC)
            base_url = source.base_url
            configuration = dict(source.configuration)

        async with httpx.AsyncClient(timeout=settings.jina_embedding_timeout_seconds) as client:
            service = WebsiteIngestionService(
                client,
                jina_api_key=settings.jina_api_key,
                jina_reader_base_url=settings.jina_reader_base_url,
            )
            async with asyncio.timeout(15 * 60):
                pages = await service.crawl_rendered(
                    base_url,
                    page_limit=int(configuration.get("page_limit", 100)),
                    include_paths=str(configuration.get("include_paths", "")),
                    exclude_paths=str(configuration.get("exclude_paths", "")),
                )
        await storage.ensure_ready()
        snapshots: list[tuple[ScrapedPage, str, str]] = []
        for page in pages:
            content_hash = hashlib.sha256(page.markdown.encode("utf-8")).hexdigest()
            key = f"website-runs/{run_id}/{content_hash}.md"
            await storage.put_markdown(key, page.markdown)
            snapshots.append((page, key, content_hash))

        async with database_session_scope(factory) as session:
            run = await session.get(WebsiteCrawlRun, run_id)
            if run is None or run.status == "completed":
                return
            source = await session.get(WebsiteSource, run.website_source_id)
            if source is None:
                raise RuntimeError("Website source not found.")
            await session.execute(
                update(WebsiteSourcePage)
                .where(WebsiteSourcePage.website_source_id == source.id)
                .values(discovery_status="missing", change_kind="missing")
            )
            for page, key, content_hash in snapshots:
                statement = insert(WebsiteSourcePage).values(
                    website_source_id=source.id,
                    canonical_url=page.url,
                    title=page.title,
                    selected=False,
                    discovery_status="discovered",
                    change_kind="new",
                    snapshot_key=key,
                    content_hash=content_hash,
                    last_seen_run_id=run.id,
                )
                statement = statement.on_conflict_do_update(
                    index_elements=[
                        "website_source_id",
                        "canonical_url",
                    ],
                    set_={
                        "title": page.title,
                        "discovery_status": "discovered",
                        "change_kind": case(
                            (
                                WebsiteSourcePage.content_hash == statement.excluded.content_hash,
                                "unchanged",
                            ),
                            else_="changed",
                        ),
                        "snapshot_key": key,
                        "content_hash": content_hash,
                        "last_seen_run_id": run.id,
                        "updated_at": func.now(),
                    },
                )
                await session.execute(statement)
            source.status = "awaiting_selection"
            source.selection_revision += 1
            source.last_error = None
            run.status = "completed"
            run.page_count = len(snapshots)
            run.completed_at = datetime.now(UTC)
    except Exception as exc:
        await _mark_failed(factory, run_id, str(exc))
        raise
    finally:
        await engine.dispose()


async def _embed_page(
    storage: TextStorage,
    embedding_service: JinaEmbeddingService,
    page: WebsiteSourcePage,
) -> EmbeddedPage:
    if not page.snapshot_key or not page.content_hash:
        raise RuntimeError(f"Selected page {page.id} has no successful snapshot.")
    markdown = await storage.get_text(page.snapshot_key)
    chunks = chunk_markdown(markdown)
    if not chunks:
        raise RuntimeError(f"Selected page {page.id} produced no text chunks.")
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), 64):
        batch = chunks[start : start + 64]
        result = await embedding_service.embed(
            [chunk.content for chunk in batch], task="retrieval.passage"
        )
        vectors.extend(result.embeddings)
    return EmbeddedPage(
        page.id,
        page.title,
        page.canonical_url,
        page.snapshot_key,
        page.content_hash,
        len(markdown.encode("utf-8")),
        chunks,
        vectors,
    )


async def ingest_run(run_id: uuid.UUID) -> None:
    settings = get_settings()
    engine, factory = _factory(settings.database_url)
    storage = TextStorage(settings)
    try:
        async with database_session_scope(factory) as session:
            run = await session.get(WebsiteCrawlRun, run_id)
            if run is None or run.status == "completed":
                return
            source = await session.get(WebsiteSource, run.website_source_id)
            if source is None:
                raise RuntimeError("Website source not found.")
            run.status = "processing"
            run.started_at = datetime.now(UTC)
            pages = list(
                (
                    await session.scalars(
                        select(WebsiteSourcePage).where(
                            WebsiteSourcePage.website_source_id == source.id,
                            WebsiteSourcePage.selected,
                            WebsiteSourcePage.discovery_status == "discovered",
                        )
                    )
                ).all()
            )
            knowledge_base_id = source.knowledge_base_id
            source_id = source.id
        if not pages:
            raise RuntimeError("No selected pages are available for ingestion.")

        await storage.ensure_ready()
        async with httpx.AsyncClient(timeout=settings.jina_embedding_timeout_seconds) as client:
            embedding_service = JinaEmbeddingService(
                client,
                api_key=settings.jina_api_key,
                endpoint=settings.jina_embeddings_url,
                model=settings.jina_embedding_model,
                dimensions=settings.jina_embedding_dimensions,
            )
            embedded = [await _embed_page(storage, embedding_service, page) for page in pages]

        async with database_session_scope(factory) as session:
            run = await session.scalar(
                select(WebsiteCrawlRun).where(WebsiteCrawlRun.id == run_id).with_for_update()
            )
            if run is None or run.status == "completed":
                return
            source = await session.get(WebsiteSource, source_id)
            embedding_set = await session.scalar(
                select(EmbeddingSet).where(EmbeddingSet.status == "active")
            )
            knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
            if source is None or embedding_set is None or knowledge_base is None:
                raise RuntimeError("Ingestion dependencies are missing.")
            changed = False
            selected_urls = {page.url for page in embedded}
            for page in embedded:
                document = await session.scalar(
                    select(Document).where(
                        Document.website_source_id == source.id,
                        Document.canonical_url == page.url,
                    )
                )
                if document is not None and document.active_version_id:
                    active_version = await session.get(DocumentVersion, document.active_version_id)
                    if active_version is not None and active_version.file_hash == page.content_hash:
                        continue
                if document is None:
                    document = Document(
                        knowledge_base_id=knowledge_base.id,
                        website_source_id=source.id,
                        title=page.title,
                        source_url=page.url,
                        canonical_url=page.url,
                    )
                    session.add(document)
                    await session.flush()
                current_version = await session.scalar(
                    select(func.coalesce(func.max(DocumentVersion.version), 0)).where(
                        DocumentVersion.document_id == document.id
                    )
                )
                next_version = (current_version or 0) + 1
                version = DocumentVersion(
                    document_id=document.id,
                    version=next_version,
                    storage_key=page.storage_key,
                    file_hash=page.content_hash,
                    file_size=page.markdown_size,
                    processing_status="indexing",
                )
                session.add(version)
                await session.flush()
                await session.execute(
                    update(DocumentChunk)
                    .where(DocumentChunk.document_id == document.id)
                    .values(is_active=False)
                )
                old_chunk_ids = select(DocumentChunk.id).where(
                    DocumentChunk.document_id == document.id
                )
                await session.execute(
                    update(ChunkEmbedding)
                    .where(ChunkEmbedding.chunk_id.in_(old_chunk_ids))
                    .values(is_active=False)
                )
                for index, (chunk, vector) in enumerate(
                    zip(page.chunks, page.embeddings, strict=True)
                ):
                    chunk_row = DocumentChunk(
                        knowledge_base_id=knowledge_base.id,
                        document_id=document.id,
                        document_version_id=version.id,
                        chunk_index=index,
                        content=chunk.content,
                        token_count=chunk.token_count,
                        section_heading=chunk.section_heading,
                        is_active=True,
                    )
                    session.add(chunk_row)
                    await session.flush()
                    session.add(
                        ChunkEmbedding(
                            chunk_id=chunk_row.id,
                            knowledge_base_id=knowledge_base.id,
                            embedding_set_id=embedding_set.id,
                            embedding=vector,
                            is_active=True,
                        )
                    )
                version.processing_status = "ready"
                version.processed_at = datetime.now(UTC)
                document.active_version_id = version.id
                document.status = "ready"
                document.title = page.title
                changed = True

            excluded = list(
                (
                    await session.scalars(
                        select(Document).where(
                            Document.website_source_id == source.id,
                            Document.canonical_url.not_in(selected_urls),
                            Document.status == "ready",
                        )
                    )
                ).all()
            )
            for document in excluded:
                document.status = "deleted"
                excluded_chunk_ids = select(DocumentChunk.id).where(
                    DocumentChunk.document_id == document.id
                )
                await session.execute(
                    update(ChunkEmbedding)
                    .where(ChunkEmbedding.chunk_id.in_(excluded_chunk_ids))
                    .values(is_active=False)
                )
                await session.execute(
                    update(DocumentChunk)
                    .where(DocumentChunk.document_id == document.id)
                    .values(is_active=False)
                )
                changed = True
            if changed:
                knowledge_base.knowledge_version += 1
            source.status = "ready"
            source.last_success_at = datetime.now(UTC)
            source.last_error = None
            run.status = "completed"
            run.page_count = len(embedded)
            run.completed_at = datetime.now(UTC)
    except Exception as exc:
        await _mark_failed(factory, run_id, str(exc))
        raise
    finally:
        await engine.dispose()
