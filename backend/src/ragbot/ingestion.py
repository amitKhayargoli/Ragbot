import asyncio
import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ragbot.chunking import TextChunk, chunk_document, remove_navigation_link_lists
from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.embeddings import OllamaEmbeddingClient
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
from ragbot.pdf_ingestion import extract_pdf
from ragbot.query_embeddings import (
    build_embedding_client,
    load_active_embedding_set,
    validate_active_embedding_set,
)
from ragbot.settings import get_settings
from ragbot.storage import TextStorage
from ragbot.website_ingestion import ScrapedPage, WebsiteIngestionService


async def ingest_document(document_id: uuid.UUID) -> None:
    """Extract, chunk and embed a dashboard document (pasted text or PDF)."""
    settings = get_settings()
    engine, factory = _factory(settings.database_url)
    storage = TextStorage(settings)
    try:
        async with database_session_scope(factory) as session:
            document = await session.get(Document, document_id)
            if document is None:
                return
            version = await session.scalar(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document.id)
                .order_by(DocumentVersion.version.desc())
                .limit(1)
            )
            if version is None:
                raise RuntimeError("Document version is missing.")
            knowledge_base_id = document.knowledge_base_id
            document_kind = document.kind
            version_id = version.id
            storage_key = version.storage_key
            original_key = version.original_key

        await storage.ensure_ready()
        warning: str | None = None
        page_count: int | None = version.page_count
        if document_kind == "pdf":
            if not original_key:
                raise RuntimeError("The original PDF file is missing.")
            pdf_bytes = await storage.get_bytes(original_key)
            extraction = await asyncio.to_thread(
                extract_pdf,
                pdf_bytes,
                max_pages=settings.pdf_max_pages,
                min_page_chars=settings.pdf_min_page_chars,
            )
            markdown = extraction.to_markdown()
            await storage.put_markdown(storage_key, markdown)
            page_count = extraction.page_count
            warning = extraction.warning()
        else:
            markdown = await storage.get_text(storage_key)
        chunks = chunk_document(markdown)
        if not chunks:
            raise RuntimeError("The document produced no text chunks.")
        async with database_session_scope(factory) as session:
            active_set = await load_active_embedding_set(session)
        validate_active_embedding_set(active_set, settings)
        async with httpx.AsyncClient(timeout=settings.ollama_embedding_timeout_seconds) as client:
            embedding_client = build_embedding_client(client, active_set, settings)
            result = await embedding_client.embed_documents([chunk.content for chunk in chunks])

        async with database_session_scope(factory) as session:
            document = await session.get(Document, document_id)
            version = await session.get(DocumentVersion, version_id)
            embedding_set = await session.get(EmbeddingSet, active_set.id)
            knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
            if (
                document is None
                or version is None
                or embedding_set is None
                or knowledge_base is None
            ):
                raise RuntimeError("Document ingestion dependencies are missing.")
            old_chunk_ids = select(DocumentChunk.id).where(DocumentChunk.document_id == document.id)
            await session.execute(
                update(ChunkEmbedding)
                .where(ChunkEmbedding.chunk_id.in_(old_chunk_ids))
                .values(is_active=False)
            )
            await session.execute(
                update(DocumentChunk)
                .where(DocumentChunk.document_id == document.id)
                .values(is_active=False)
            )
            for index, (chunk, vector) in enumerate(zip(chunks, result.embeddings, strict=True)):
                chunk_row = DocumentChunk(
                    knowledge_base_id=knowledge_base.id,
                    document_id=document.id,
                    document_version_id=version.id,
                    chunk_index=index,
                    content=chunk.content,
                    token_count=chunk.token_count,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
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
            version.processing_error = warning
            version.page_count = page_count
            document.active_version_id = version.id
            document.status = "ready"
            knowledge_base.knowledge_version += 1
    except Exception as exc:
        async with database_session_scope(factory) as session:
            document = await session.get(Document, document_id)
            if document is not None:
                document.status = "failed"
                version = await session.scalar(
                    select(DocumentVersion)
                    .where(DocumentVersion.document_id == document.id)
                    .order_by(DocumentVersion.version.desc())
                    .limit(1)
                )
                if version is not None:
                    version.processing_status = "failed"
                    version.processing_error = str(exc)[:4000]
        raise
    finally:
        await engine.dispose()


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

        await storage.ensure_ready()

        async def save_page(page: ScrapedPage) -> None:
            markdown = remove_navigation_link_lists(page.markdown)
            unavailable = bool(
                re.search(
                    r"(?im)^Final URL:\s+https?://\S+/(?:404|not-found)(?:[/?#]|$)",
                    markdown,
                )
            )
            title = (
                f"{page.url.rstrip('/').rsplit('/', 1)[-1].upper()} (unavailable)"
                if unavailable
                else page.title
            )
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            key = f"website-runs/{run_id}/{content_hash}.md"
            await storage.put_markdown(key, markdown)
            async with database_session_scope(factory) as session:
                run = await session.get(WebsiteCrawlRun, run_id)
                if run is None:
                    raise RuntimeError("Crawl run not found.")
                statement = insert(WebsiteSourcePage).values(
                    website_source_id=run.website_source_id,
                    canonical_url=page.url,
                    title=title,
                    selected=False,
                    discovery_status="missing" if unavailable else "discovered",
                    change_kind="missing" if unavailable else "new",
                    snapshot_key=key,
                    content_hash=content_hash,
                    last_seen_run_id=run.id,
                )
                statement = statement.on_duplicate_key_update(
                    title=title,
                    discovery_status="missing" if unavailable else "discovered",
                    change_kind="missing"
                    if unavailable
                    else case(
                        (
                            WebsiteSourcePage.content_hash == statement.inserted.content_hash,
                            "unchanged",
                        ),
                        else_="changed",
                    ),
                    snapshot_key=key,
                    content_hash=content_hash,
                    last_seen_run_id=run.id,
                    updated_at=func.now(),
                )
                await session.execute(statement)
                if unavailable:
                    run.failed_count += 1
                else:
                    run.page_count += 1

        failed_pages = 0

        async def save_page_error(_: str) -> None:
            nonlocal failed_pages
            failed_pages += 1

        async with httpx.AsyncClient(timeout=settings.reader_timeout_seconds) as client:
            service = WebsiteIngestionService(
                client,
                jina_api_key=settings.jina_api_key,
                jina_reader_base_url=settings.jina_reader_base_url,
            )
            async with asyncio.timeout(15 * 60):
                await service.crawl_rendered(
                    base_url,
                    page_limit=int(configuration.get("page_limit", 100)),
                    include_paths=str(configuration.get("include_paths", "")),
                    exclude_paths=str(configuration.get("exclude_paths", "")),
                    on_page=save_page,
                    on_page_error=save_page_error,
                    extra_urls=list(configuration.get("extra_urls", [])),
                )

        async with database_session_scope(factory) as session:
            run = await session.get(WebsiteCrawlRun, run_id)
            if run is None or run.status == "completed":
                return
            source = await session.get(WebsiteSource, run.website_source_id)
            if source is None:
                raise RuntimeError("Website source not found.")
            await session.execute(
                update(WebsiteSourcePage)
                .where(
                    WebsiteSourcePage.website_source_id == source.id,
                    or_(
                        WebsiteSourcePage.last_seen_run_id.is_(None),
                        WebsiteSourcePage.last_seen_run_id != run.id,
                    ),
                )
                .values(discovery_status="missing", change_kind="missing")
            )
            source.status = "awaiting_selection"
            source.last_crawl_at = datetime.now(UTC)
            source.selection_revision += 1
            run.failed_count = failed_pages
            source.last_error = (
                f"{failed_pages} page(s) could not be extracted." if failed_pages else None
            )
            run.status = "completed"
            run.completed_at = datetime.now(UTC)
    except Exception as exc:
        await _mark_failed(factory, run_id, str(exc))
        raise
    finally:
        await engine.dispose()


async def _embed_page(
    storage: TextStorage,
    embedding_client: OllamaEmbeddingClient,
    page: WebsiteSourcePage,
) -> EmbeddedPage:
    if not page.snapshot_key or not page.content_hash:
        raise RuntimeError(f"Selected page {page.id} has no successful snapshot.")
    markdown = await storage.get_text(page.snapshot_key)
    chunks = chunk_document(markdown)
    if not chunks:
        raise RuntimeError(f"Selected page {page.id} produced no text chunks.")
    result = await embedding_client.embed_documents([chunk.content for chunk in chunks])
    return EmbeddedPage(
        page.id,
        page.title,
        page.canonical_url,
        page.snapshot_key,
        page.content_hash,
        len(markdown.encode("utf-8")),
        chunks,
        result.embeddings,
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
        async with database_session_scope(factory) as session:
            active_set = await load_active_embedding_set(session)
        validate_active_embedding_set(active_set, settings)
        async with httpx.AsyncClient(timeout=settings.ollama_embedding_timeout_seconds) as client:
            embedding_client = build_embedding_client(client, active_set, settings)
            embedded = [await _embed_page(storage, embedding_client, page) for page in pages]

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
            if (
                embedding_set.id != active_set.id
                or embedding_set.provider != active_set.provider
                or embedding_set.model != active_set.model
                or embedding_set.dimension != active_set.dimension
            ):
                raise RuntimeError(
                    "The active embedding set changed during ingestion. Run the ingestion again."
                )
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
                        kind="website",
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
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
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
