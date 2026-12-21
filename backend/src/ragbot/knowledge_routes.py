import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.dependencies import database_session
from ragbot.models import (
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentVersion,
    KnowledgeBase,
    WebsiteCrawlRun,
    WebsiteSource,
    WebsiteSourcePage,
)
from ragbot.settings import get_settings
from ragbot.storage import TextStorage, get_text_storage
from ragbot.website_ingestion import WebsiteIngestionError, normalize_public_url

router = APIRouter(prefix="/api/v1", tags=["knowledge"])
Database = Annotated[AsyncSession, Depends(database_session)]
Storage = Annotated[TextStorage, Depends(get_text_storage)]
logger = logging.getLogger(__name__)
PREVIEW_MAX_BYTES = 1024 * 1024


class KnowledgeBaseCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=5000)] = ""


class KnowledgeBaseResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    status: str
    knowledge_version: int


class TextDocumentCreate(BaseModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    content: Annotated[str, Field(min_length=20, max_length=20_000)]


class TextDocumentResponse(BaseModel):
    id: uuid.UUID
    title: str
    kind: str = "text"
    file_name: str | None = None
    content_bytes: int
    page_count: int | None = None
    status: str
    updated_at: datetime
    processing_error: str | None = None


class DocumentPreviewResponse(BaseModel):
    document_id: uuid.UUID
    title: str
    kind: str
    file_name: str | None
    status: str
    markdown: str
    content_bytes: int
    page_count: int | None
    updated_at: datetime
    truncated: bool


class WebsiteSourceConfiguration(BaseModel):
    page_limit: int
    include_paths: str
    exclude_paths: str
    extra_urls: list[str] = Field(default_factory=list)


class WebsiteExtraPage(BaseModel):
    url: str


class WebsiteSourceCreate(BaseModel):
    url: str
    page_limit: Annotated[int, Field(ge=1, le=100)] = 100
    include_paths: Annotated[str, Field(max_length=2000)] = ""
    exclude_paths: Annotated[str, Field(max_length=2000)] = ""


class CrawlRunResponse(BaseModel):
    id: uuid.UUID
    status: str
    kind: str
    page_count: int
    failed_count: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class WebsiteSourceResponse(BaseModel):
    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    base_url: str
    status: str
    selection_revision: int
    configuration: WebsiteSourceConfiguration
    page_count: int
    selected_page_count: int
    last_crawl_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    latest_run: CrawlRunResponse | None


class WebsitePageResponse(BaseModel):
    id: uuid.UUID
    title: str
    url: str
    selected: bool
    status: str
    change_kind: str
    updated_at: datetime
    preview_available: bool


class WebsitePagePreviewResponse(BaseModel):
    page_id: uuid.UUID
    title: str
    url: str
    markdown: str
    content_hash: str
    content_bytes: int
    updated_at: datetime
    truncated: bool


class WebsitePagesResponse(BaseModel):
    selection_revision: int
    pages: list[WebsitePageResponse]


class PageSelectionRequest(BaseModel):
    expected_revision: int
    included_page_ids: Annotated[list[uuid.UUID], Field(max_length=100)]


class WebsiteIngestionRequest(PageSelectionRequest):
    pass


class WebsiteIngestionResponse(BaseModel):
    selection_revision: int
    run: CrawlRunResponse


async def _source(session: AsyncSession, source_id: uuid.UUID) -> WebsiteSource:
    source = await session.scalar(
        select(WebsiteSource).where(
            WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None)
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    return source


def _require_ingestion_enabled() -> None:
    if not get_settings().ingestion_enabled:
        raise HTTPException(status_code=503, detail="Website ingestion is disabled.")


def _conflict(code: str, message: str, **context: object) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": code, "message": message, **context},
    )


async def _active_run(session: AsyncSession, source_id: uuid.UUID) -> WebsiteCrawlRun | None:
    return await session.scalar(
        select(WebsiteCrawlRun)
        .where(
            WebsiteCrawlRun.website_source_id == source_id,
            WebsiteCrawlRun.status.in_(("queued", "claimed", "processing")),
        )
        .order_by(WebsiteCrawlRun.created_at.desc())
        .limit(1)
    )


async def _latest_run(session: AsyncSession, source_id: uuid.UUID) -> WebsiteCrawlRun | None:
    return await session.scalar(
        select(WebsiteCrawlRun)
        .where(WebsiteCrawlRun.website_source_id == source_id)
        .order_by(WebsiteCrawlRun.created_at.desc())
        .limit(1)
    )


def _run_response(run: WebsiteCrawlRun) -> CrawlRunResponse:
    return CrawlRunResponse(
        id=run.id,
        status=run.status,
        kind=run.kind,
        page_count=run.page_count,
        failed_count=run.failed_count,
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


async def _source_response(
    session: AsyncSession,
    source: WebsiteSource,
    *,
    latest_run: WebsiteCrawlRun | None = None,
) -> WebsiteSourceResponse:
    page_count = await session.scalar(
        select(func.count())
        .select_from(WebsiteSourcePage)
        .where(WebsiteSourcePage.website_source_id == source.id)
    )
    selected_page_count = await session.scalar(
        select(func.count())
        .select_from(WebsiteSourcePage)
        .where(
            WebsiteSourcePage.website_source_id == source.id,
            WebsiteSourcePage.selected,
            WebsiteSourcePage.discovery_status == "discovered",
        )
    )
    run = latest_run or await _latest_run(session, source.id)
    configuration = source.configuration
    return WebsiteSourceResponse(
        id=source.id,
        knowledge_base_id=source.knowledge_base_id,
        base_url=source.base_url,
        status=source.status,
        selection_revision=source.selection_revision,
        configuration=WebsiteSourceConfiguration(
            page_limit=int(configuration.get("page_limit", 100)),
            include_paths=str(configuration.get("include_paths", "")),
            exclude_paths=str(configuration.get("exclude_paths", "")),
            extra_urls=list(configuration.get("extra_urls", [])),
        ),
        page_count=page_count or 0,
        selected_page_count=selected_page_count or 0,
        last_crawl_at=source.last_crawl_at,
        last_success_at=source.last_success_at,
        last_error=source.last_error,
        latest_run=_run_response(run) if run else None,
    )


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseResponse])
async def list_knowledge_bases(session: Database) -> list[KnowledgeBase]:
    return list(
        (
            await session.scalars(
                select(KnowledgeBase)
                .where(KnowledgeBase.status == "active")
                .order_by(KnowledgeBase.name)
            )
        ).all()
    )


@router.post("/knowledge-bases", response_model=KnowledgeBaseResponse, status_code=201)
async def create_knowledge_base(payload: KnowledgeBaseCreate, session: Database) -> KnowledgeBase:
    knowledge_base = KnowledgeBase(
        name=payload.name.strip(),
        description=payload.description.strip(),
    )
    session.add(knowledge_base)
    await session.flush()
    return knowledge_base


def _text_document_response(
    document: Document, version: DocumentVersion | None
) -> TextDocumentResponse:
    return TextDocumentResponse(
        id=document.id,
        title=document.title,
        kind=document.kind,
        file_name=document.file_name,
        content_bytes=version.file_size if version else 0,
        page_count=version.page_count if version else None,
        status=document.status,
        updated_at=document.updated_at,
        processing_error=version.processing_error if version else None,
    )


@router.get(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=list[TextDocumentResponse],
)
async def list_text_documents(
    knowledge_base_id: uuid.UUID, session: Database
) -> list[TextDocumentResponse]:
    if await session.get(KnowledgeBase, knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    documents = list(
        (
            await session.scalars(
                select(Document)
                .where(
                    Document.knowledge_base_id == knowledge_base_id,
                    Document.website_source_id.is_(None),
                    Document.status != "deleted",
                )
                .order_by(Document.created_at.desc())
            )
        ).all()
    )
    responses: list[TextDocumentResponse] = []
    for document in documents:
        version = await session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.version.desc())
            .limit(1)
        )
        responses.append(_text_document_response(document, version))
    return responses


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=TextDocumentResponse,
    status_code=202,
)
async def create_text_document(
    knowledge_base_id: uuid.UUID,
    payload: TextDocumentCreate,
    session: Database,
    storage: Storage,
) -> TextDocumentResponse:
    knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    content = payload.content.strip()
    title = payload.title.strip()
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    document = Document(
        knowledge_base_id=knowledge_base.id,
        kind="text",
        title=title,
        status="processing",
    )
    session.add(document)
    await session.flush()
    storage_key = f"documents/{document.id}/{content_hash}.md"
    await storage.put_markdown(storage_key, content)
    version = DocumentVersion(
        document_id=document.id,
        version=1,
        storage_key=storage_key,
        file_hash=content_hash,
        file_size=len(content.encode("utf-8")),
        processing_status="queued",
    )
    session.add(version)
    await session.flush()
    return _text_document_response(document, version)


def _pdf_title(file_name: str) -> str:
    stem = file_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if stem.lower().endswith(".pdf"):
        stem = stem[:-4]
    stem = stem.strip() or "Document"
    return stem[:200]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents/pdf",
    response_model=TextDocumentResponse,
    status_code=202,
)
async def upload_pdf_document(
    knowledge_base_id: uuid.UUID,
    session: Database,
    storage: Storage,
    file: Annotated[UploadFile, File()],
) -> TextDocumentResponse:
    knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    settings = get_settings()
    data = await file.read(settings.pdf_max_bytes + 1)
    file_name = (file.filename or "document.pdf").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if not file_name.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_pdf", "message": "Only PDF files are supported."},
        )
    if len(data) > settings.pdf_max_bytes:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "pdf_too_large",
                "message": "PDF files must be 20 MB or smaller.",
            },
        )
    content_hash = hashlib.sha256(data).hexdigest()
    duplicate = await session.scalar(
        select(Document.id)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .where(
            Document.knowledge_base_id == knowledge_base.id,
            Document.kind == "pdf",
            Document.status != "deleted",
            DocumentVersion.file_hash == content_hash,
        )
        .limit(1)
    )
    if duplicate is not None:
        raise _conflict(
            "duplicate_document",
            "This PDF is already in the knowledge base.",
        )
    document = Document(
        knowledge_base_id=knowledge_base.id,
        kind="pdf",
        title=_pdf_title(file_name),
        file_name=file_name,
        status="processing",
    )
    session.add(document)
    await session.flush()
    original_key = f"documents/{document.id}/{content_hash}.pdf"
    storage_key = f"documents/{document.id}/{content_hash}.md"
    await storage.put_bytes(original_key, data)
    version = DocumentVersion(
        document_id=document.id,
        version=1,
        storage_key=storage_key,
        original_key=original_key,
        file_hash=content_hash,
        file_size=len(data),
        processing_status="queued",
    )
    session.add(version)
    await session.flush()
    return _text_document_response(document, version)


@router.post(
    "/documents/{document_id}/reingest",
    response_model=TextDocumentResponse,
    status_code=202,
)
async def reingest_document(document_id: uuid.UUID, session: Database) -> TextDocumentResponse:
    document = await session.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.website_source_id.is_(None),
            Document.status != "deleted",
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    versions = list(
        (
            await session.scalars(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document.id)
                .order_by(DocumentVersion.version.desc())
            )
        ).all()
    )
    if not versions:
        raise HTTPException(status_code=404, detail="Document version not found.")
    latest = versions[0]
    if latest.processing_status in {"queued", "indexing"}:
        raise _conflict(
            "ingestion_in_progress",
            "This document is already being processed.",
        )
    source = latest
    if document.active_version_id is not None:
        active = await session.get(DocumentVersion, document.active_version_id)
        if active is not None:
            source = active
    version = DocumentVersion(
        document_id=document.id,
        version=latest.version + 1,
        storage_key=source.storage_key,
        original_key=source.original_key,
        file_hash=source.file_hash,
        file_size=source.file_size,
        page_count=source.page_count,
        processing_status="queued",
    )
    session.add(version)
    document.status = "processing"
    await session.flush()
    await session.refresh(document)
    return _text_document_response(document, version)


@router.get("/documents/{document_id}/preview", response_model=DocumentPreviewResponse)
async def get_document_preview(
    document_id: uuid.UUID,
    response: Response,
    session: Database,
    storage: Storage,
) -> DocumentPreviewResponse:
    document = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.website_source_id.is_(None),
            Document.status != "deleted",
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    version = (
        await session.get(DocumentVersion, document.active_version_id)
        if document.active_version_id is not None
        else None
    )
    if version is None:
        raise _conflict(
            "preview_unavailable",
            "The latest extracted content is not available for this document.",
        )
    try:
        markdown, content_bytes, truncated = await storage.get_text_preview(
            version.storage_key,
            PREVIEW_MAX_BYTES,
        )
    except (OSError, UnicodeError) as exc:
        logger.warning(
            "Document preview storage read failed",
            extra={"document_id": str(document.id)},
            exc_info=exc,
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "preview_storage_unavailable",
                "message": "The extracted content could not be loaded. Try again shortly.",
            },
        ) from exc
    response.headers["Cache-Control"] = "private, no-store"
    return DocumentPreviewResponse(
        document_id=document.id,
        title=document.title,
        kind=document.kind,
        file_name=document.file_name,
        status=document.status,
        markdown=markdown,
        content_bytes=content_bytes,
        page_count=version.page_count,
        updated_at=document.updated_at,
        truncated=truncated,
    )


@router.delete("/documents/{document_id}", status_code=204)
async def delete_text_document(document_id: uuid.UUID, session: Database) -> None:
    document = await session.get(Document, document_id)
    if document is None or document.website_source_id is not None:
        raise HTTPException(status_code=404, detail="Document not found.")
    document.status = "deleted"
    chunk_ids = select(DocumentChunk.id).where(DocumentChunk.document_id == document.id)
    await session.execute(
        update(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(chunk_ids)).values(is_active=False)
    )
    await session.execute(
        update(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
        .values(is_active=False)
    )
    knowledge_base = await session.get(KnowledgeBase, document.knowledge_base_id)
    if knowledge_base is not None:
        knowledge_base.knowledge_version += 1


@router.post(
    "/knowledge-bases/{knowledge_base_id}/website-sources",
    response_model=WebsiteSourceResponse,
    status_code=202,
)
async def create_website_source(
    knowledge_base_id: uuid.UUID, payload: WebsiteSourceCreate, session: Database
) -> WebsiteSourceResponse:
    _require_ingestion_enabled()
    knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    base_url = normalize_public_url(payload.url)
    duplicate = await session.scalar(
        select(WebsiteSource.id).where(
            WebsiteSource.knowledge_base_id == knowledge_base.id,
            WebsiteSource.base_url == base_url,
            WebsiteSource.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise _conflict("duplicate_source", "This website is already in the knowledge base.")
    source = WebsiteSource(
        knowledge_base_id=knowledge_base.id,
        base_url=base_url,
        configuration={
            "page_limit": payload.page_limit,
            "include_paths": payload.include_paths,
            "exclude_paths": payload.exclude_paths,
        },
        status="discovering",
    )
    try:
        async with session.begin_nested():
            session.add(source)
            await session.flush()
    except IntegrityError as exc:
        raise _conflict(
            "duplicate_source", "This website is already in the knowledge base."
        ) from exc
    run = WebsiteCrawlRun(
        website_source_id=source.id,
        kind="discovery",
    )
    session.add(run)
    await session.flush()
    return await _source_response(session, source, latest_run=run)


@router.get(
    "/knowledge-bases/{knowledge_base_id}/website-sources",
    response_model=list[WebsiteSourceResponse],
)
async def list_website_sources(
    knowledge_base_id: uuid.UUID, session: Database
) -> list[WebsiteSourceResponse]:
    knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found.")
    sources = list(
        (
            await session.scalars(
                select(WebsiteSource)
                .where(
                    WebsiteSource.knowledge_base_id == knowledge_base.id,
                    WebsiteSource.deleted_at.is_(None),
                )
                .order_by(WebsiteSource.created_at.desc())
            )
        ).all()
    )
    return [await _source_response(session, source) for source in sources]


@router.get("/website-sources/{source_id}/pages", response_model=WebsitePagesResponse)
async def list_website_pages(source_id: uuid.UUID, session: Database) -> WebsitePagesResponse:
    source = await _source(session, source_id)
    run = await _latest_run(session, source.id)
    statement = select(WebsiteSourcePage).where(WebsiteSourcePage.website_source_id == source.id)
    if (
        run is not None
        and run.kind == "discovery"
        and run.status in {"queued", "claimed", "processing"}
    ):
        statement = statement.where(WebsiteSourcePage.last_seen_run_id == run.id)
    pages = list(
        (
            await session.scalars(statement.order_by(WebsiteSourcePage.canonical_url).limit(100))
        ).all()
    )
    return WebsitePagesResponse(
        selection_revision=source.selection_revision,
        pages=[
            WebsitePageResponse(
                id=page.id,
                title=page.title,
                url=page.canonical_url,
                selected=page.selected,
                status=page.discovery_status,
                change_kind=page.change_kind,
                updated_at=page.updated_at,
                preview_available=bool(page.snapshot_key and page.content_hash),
            )
            for page in pages
        ],
    )


@router.get(
    "/website-sources/{source_id}/pages/{page_id}/preview",
    response_model=WebsitePagePreviewResponse,
)
async def get_website_page_preview(
    source_id: uuid.UUID,
    page_id: uuid.UUID,
    response: Response,
    session: Database,
    storage: Storage,
) -> WebsitePagePreviewResponse:
    source = await _source(session, source_id)
    page = await session.scalar(
        select(WebsiteSourcePage).where(
            WebsiteSourcePage.id == page_id,
            WebsiteSourcePage.website_source_id == source.id,
        )
    )
    if page is None:
        raise HTTPException(status_code=404, detail="Website page not found.")
    if not page.snapshot_key or not page.content_hash:
        raise _conflict(
            "preview_unavailable",
            "The latest scraped content is not available for this page.",
        )
    try:
        markdown, content_bytes, truncated = await storage.get_text_preview(
            page.snapshot_key,
            PREVIEW_MAX_BYTES,
        )
    except (OSError, UnicodeError) as exc:
        logger.warning(
            "Website page preview storage read failed",
            extra={"source_id": str(source.id), "page_id": str(page.id)},
            exc_info=exc,
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "preview_storage_unavailable",
                "message": "The scraped content could not be loaded. Try again shortly.",
            },
        ) from exc
    response.headers["Cache-Control"] = "private, no-store"
    return WebsitePagePreviewResponse(
        page_id=page.id,
        title=page.title,
        url=page.canonical_url,
        markdown=markdown,
        content_hash=page.content_hash,
        content_bytes=content_bytes,
        updated_at=page.updated_at,
        truncated=truncated,
    )


@router.put("/website-sources/{source_id}/page-selection", status_code=204)
async def update_page_selection(
    source_id: uuid.UUID, payload: PageSelectionRequest, session: Database
) -> None:
    source = await session.scalar(
        select(WebsiteSource)
        .where(WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None))
        .with_for_update()
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    if source.selection_revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Website page selection is stale.")
    unique_ids = set(payload.included_page_ids)
    if unique_ids:
        matched = await session.scalar(
            select(func.count())
            .select_from(WebsiteSourcePage)
            .where(
                WebsiteSourcePage.website_source_id == source.id,
                WebsiteSourcePage.id.in_(unique_ids),
            )
        )
        if matched != len(unique_ids):
            raise HTTPException(status_code=422, detail="Selection contains unknown pages.")
    await session.execute(
        update(WebsiteSourcePage)
        .where(WebsiteSourcePage.website_source_id == source.id)
        .values(selected=False)
    )
    if unique_ids:
        await session.execute(
            update(WebsiteSourcePage)
            .where(WebsiteSourcePage.id.in_(unique_ids))
            .values(selected=True)
        )
    source.selection_revision += 1


@router.post(
    "/website-sources/{source_id}/discoveries",
    response_model=CrawlRunResponse,
    status_code=202,
)
async def create_discovery(source_id: uuid.UUID, session: Database) -> CrawlRunResponse:
    _require_ingestion_enabled()
    source = await session.scalar(
        select(WebsiteSource)
        .where(WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None))
        .with_for_update()
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    active = await _active_run(session, source.id)
    if active is not None:
        raise _conflict(
            "active_run_exists",
            "A crawl is already active for this source.",
            active_run_id=str(active.id),
        )
    run = WebsiteCrawlRun(
        website_source_id=source.id,
        kind="discovery",
    )
    session.add(run)
    await session.flush()
    source.status = "discovering"
    source.last_error = None
    return _run_response(run)


@router.post(
    "/website-sources/{source_id}/extra-pages",
    response_model=WebsiteSourceResponse,
    status_code=202,
)
async def add_extra_page(
    source_id: uuid.UUID, payload: WebsiteExtraPage, session: Database
) -> WebsiteSourceResponse:
    _require_ingestion_enabled()
    source = await session.scalar(
        select(WebsiteSource)
        .where(WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None))
        .with_for_update()
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    active = await _active_run(session, source.id)
    if active is not None:
        raise _conflict("active_run_exists", "A crawl is already active for this source.")
    try:
        url = normalize_public_url(payload.url)
    except WebsiteIngestionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if (
        urlsplit(url).netloc != urlsplit(source.base_url).netloc
        or urlsplit(url).scheme != urlsplit(source.base_url).scheme
    ):
        raise HTTPException(status_code=422, detail="Page must belong to this website.")
    configuration = dict(source.configuration)
    extra_urls = list(configuration.get("extra_urls", []))
    if url not in extra_urls:
        if len(extra_urls) >= 20:
            raise HTTPException(status_code=422, detail="Limit of 20 additional pages reached.")
        extra_urls.append(url)
    configuration["extra_urls"] = extra_urls
    source.configuration = configuration
    run = WebsiteCrawlRun(website_source_id=source.id, kind="discovery")
    session.add(run)
    await session.flush()
    source.status = "discovering"
    source.last_error = None
    return await _source_response(session, source, latest_run=run)


@router.post(
    "/website-sources/{source_id}/ingestions",
    response_model=WebsiteIngestionResponse,
    status_code=202,
)
async def create_ingestion(
    source_id: uuid.UUID,
    payload: WebsiteIngestionRequest,
    session: Database,
) -> WebsiteIngestionResponse:
    _require_ingestion_enabled()
    source = await session.scalar(
        select(WebsiteSource)
        .where(WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None))
        .with_for_update()
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    active = await _active_run(session, source.id)
    if active is not None:
        raise _conflict(
            "active_run_exists",
            "A crawl is already active for this source.",
            active_run_id=str(active.id),
        )
    if source.selection_revision != payload.expected_revision:
        raise _conflict(
            "selection_revision_conflict",
            "Website page selection is stale.",
            current_revision=source.selection_revision,
        )
    included_ids = set(payload.included_page_ids)
    if not included_ids:
        raise HTTPException(status_code=422, detail="Select at least one discovered page.")
    matched = await session.scalar(
        select(func.count())
        .select_from(WebsiteSourcePage)
        .where(
            WebsiteSourcePage.website_source_id == source.id,
            WebsiteSourcePage.id.in_(included_ids),
            WebsiteSourcePage.discovery_status == "discovered",
        )
    )
    if matched != len(included_ids):
        raise HTTPException(status_code=422, detail="Selection contains unavailable pages.")
    await session.execute(
        update(WebsiteSourcePage)
        .where(WebsiteSourcePage.website_source_id == source.id)
        .values(selected=False)
    )
    await session.execute(
        update(WebsiteSourcePage)
        .where(WebsiteSourcePage.id.in_(included_ids))
        .values(selected=True)
    )
    source.selection_revision += 1
    source.status = "queued"
    source.last_crawl_at = datetime.now(UTC)
    source.last_error = None
    run = WebsiteCrawlRun(
        website_source_id=source.id,
        kind="ingestion",
    )
    session.add(run)
    await session.flush()
    return WebsiteIngestionResponse(
        selection_revision=source.selection_revision,
        run=_run_response(run),
    )


@router.post(
    "/website-sources/{source_id}/crawls",
    response_model=CrawlRunResponse,
    status_code=202,
)
async def create_crawl(source_id: uuid.UUID, session: Database) -> WebsiteCrawlRun:
    _require_ingestion_enabled()
    source = await _source(session, source_id)
    active_run = await _active_run(session, source.id)
    if active_run is not None:
        raise _conflict(
            "active_run_exists",
            "A crawl is already active for this source.",
            active_run_id=str(active_run.id),
        )
    selected_count = await session.scalar(
        select(func.count())
        .select_from(WebsiteSourcePage)
        .where(WebsiteSourcePage.website_source_id == source.id, WebsiteSourcePage.selected)
    )
    if not selected_count:
        raise HTTPException(status_code=409, detail="Select at least one page before ingestion.")
    run = WebsiteCrawlRun(
        website_source_id=source.id,
        kind="ingestion",
    )
    session.add(run)
    await session.flush()
    source.status = "queued"
    source.last_crawl_at = datetime.now(UTC)
    return run


@router.get("/website-sources/{source_id}/crawls/{run_id}", response_model=CrawlRunResponse)
async def get_crawl(source_id: uuid.UUID, run_id: uuid.UUID, session: Database) -> WebsiteCrawlRun:
    run = await session.scalar(
        select(WebsiteCrawlRun).where(
            WebsiteCrawlRun.id == run_id, WebsiteCrawlRun.website_source_id == source_id
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Crawl run not found.")
    return run


@router.delete("/website-sources/{source_id}", status_code=204)
async def delete_website_source(source_id: uuid.UUID, session: Database) -> None:
    source = await session.scalar(
        select(WebsiteSource)
        .where(WebsiteSource.id == source_id, WebsiteSource.deleted_at.is_(None))
        .with_for_update()
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Website source not found.")
    active = await _active_run(session, source.id)
    if active is not None:
        raise _conflict(
            "active_run_exists",
            "Wait for the active crawl to finish before deleting this source.",
            active_run_id=str(active.id),
        )
    document_ids = select(Document.id).where(Document.website_source_id == source.id)
    chunk_ids = select(DocumentChunk.id).where(DocumentChunk.document_id.in_(document_ids))
    active_chunks = await session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.id.in_(chunk_ids), DocumentChunk.is_active)
    )
    await session.execute(
        update(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(chunk_ids)).values(is_active=False)
    )
    await session.execute(
        update(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids)).values(is_active=False)
    )
    await session.execute(
        update(Document).where(Document.id.in_(document_ids)).values(status="deleted")
    )
    if active_chunks:
        knowledge_base = await session.get(KnowledgeBase, source.knowledge_base_id)
        if knowledge_base is not None:
            knowledge_base.knowledge_version += 1
    source.status = "deleted"
    source.deleted_at = datetime.now(UTC)
