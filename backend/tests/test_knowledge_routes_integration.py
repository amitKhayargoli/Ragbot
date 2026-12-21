import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from mysql_helpers import (
    APP_DATABASE_URL,
    owner_execute,
    owner_fetchall,
    owner_fetchrow,
)
from ragbot.auth_routes import require_dashboard_user
from ragbot.ingestion import discover_run
from ragbot.main import create_app
from ragbot.settings import get_settings
from ragbot.storage import get_text_storage
from ragbot.website_ingestion import ScrapedPage, WebsiteIngestionService

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

APP_URL = APP_DATABASE_URL


async def _stage_page(
    discovery_run_id: uuid.UUID,
    source_id: uuid.UUID,
    page_id: uuid.UUID,
) -> None:
    await owner_execute(
        "UPDATE website_crawl_runs SET status='completed' WHERE id=%s",
        discovery_run_id,
    )
    await owner_execute(
        "UPDATE website_sources SET status='awaiting_selection' WHERE id=%s",
        source_id,
    )
    await owner_execute(
        """INSERT INTO website_source_pages
        (id, website_source_id, canonical_url, title,
         selected, discovery_status, change_kind, snapshot_key, content_hash)
        VALUES (%s,%s,'https://example.com/help','Help',false,'discovered','new',
                'website/source/page.md', repeat('a', 64))""",
        page_id,
        source_id,
    )


@pytest.mark.asyncio
async def test_dashboard_website_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("INGESTION_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    get_settings.cache_clear()
    knowledge_base_id: str | None = None

    class PreviewStorage:
        async def get_text_preview(self, key: str, max_bytes: int) -> tuple[str, int, bool]:
            assert key == "website/source/page.md"
            assert max_bytes == 1024 * 1024
            return "# Help\n\nScraped support text.", 30, False

    app = create_app()

    async def authenticated_dashboard_user() -> None:
        return None

    app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
    app.dependency_overrides[get_text_storage] = PreviewStorage
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            knowledge = await client.post(
                "/api/v1/knowledge-bases",
                json={"name": "Support", "description": ""},
            )
            assert knowledge.status_code == 201
            knowledge_base_id = knowledge.json()["id"]

            source = await client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/website-sources",
                json={"url": "https://example.com", "page_limit": 10},
            )
            assert source.status_code == 202
            source_id = source.json()["id"]
            discovery_run_id = source.json()["latest_run"]["id"]

            duplicate = await client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/website-sources",
                json={"url": "https://example.com/"},
            )
            assert duplicate.status_code == 409
            assert duplicate.json()["detail"]["code"] == "duplicate_source"

            page_id = uuid.uuid4()
            await _stage_page(
                uuid.UUID(discovery_run_id),
                uuid.UUID(source_id),
                page_id,
            )

            pages = await client.get(f"/api/v1/website-sources/{source_id}/pages")
            assert pages.status_code == 200
            assert pages.json()["pages"][0]["selected"] is False
            assert pages.json()["pages"][0]["preview_available"] is True

            preview = await client.get(
                f"/api/v1/website-sources/{source_id}/pages/{page_id}/preview"
            )
            assert preview.status_code == 200
            assert preview.headers["cache-control"] == "private, no-store"
            assert preview.json()["markdown"] == "# Help\n\nScraped support text."
            assert preview.json()["content_hash"] == "a" * 64

            ingestion = await client.post(
                f"/api/v1/website-sources/{source_id}/ingestions",
                json={"expected_revision": 0, "included_page_ids": [str(page_id)]},
            )
            assert ingestion.status_code == 202
            assert ingestion.json()["selection_revision"] == 1
    finally:
        if knowledge_base_id is not None:
            await owner_execute(
                "DELETE FROM knowledge_bases WHERE id=%s", uuid.UUID(knowledge_base_id)
            )
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_discovery_exposes_pages_while_crawl_is_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("INGESTION_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    monkeypatch.setenv("JINA_API_KEY", "test-key")
    get_settings.cache_clear()
    first_saved = asyncio.Event()
    resume = asyncio.Event()
    knowledge_base_id: str | None = None

    async def fake_crawl(
        self: WebsiteIngestionService,
        value: str,
        *,
        on_page: Callable[[ScrapedPage], Awaitable[None]],
        **kwargs: object,
    ) -> list[ScrapedPage]:
        assert value == "https://example.com/"
        await on_page(ScrapedPage("Home", value, "# Home\nFirst page."))
        first_saved.set()
        await resume.wait()
        await on_page(ScrapedPage("About", "https://example.com/about", "# About\nSecond page."))
        return []

    monkeypatch.setattr(WebsiteIngestionService, "crawl_rendered", fake_crawl)
    app = create_app()

    async def authenticated_dashboard_user() -> None:
        return None

    app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            knowledge = await client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Live discovery {uuid.uuid4()}", "description": ""},
            )
            assert knowledge.status_code == 201
            knowledge_base_id = knowledge.json()["id"]
            source = await client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/website-sources",
                json={"url": "https://example.com", "page_limit": 10},
            )
            assert source.status_code == 202
            source_id = source.json()["id"]
            run_id = source.json()["latest_run"]["id"]
            task = asyncio.create_task(discover_run(uuid.UUID(run_id)))
            try:
                await asyncio.wait_for(first_saved.wait(), timeout=10)
                run = await client.get(f"/api/v1/website-sources/{source_id}/crawls/{run_id}")
                assert run.json()["status"] == "processing"
                assert run.json()["page_count"] == 1
                pages = await client.get(f"/api/v1/website-sources/{source_id}/pages")
                assert [page["title"] for page in pages.json()["pages"]] == ["Home"]
            finally:
                resume.set()
                await task
            run = await client.get(f"/api/v1/website-sources/{source_id}/crawls/{run_id}")
            assert run.json()["status"] == "completed"
            assert run.json()["page_count"] == 2
            pages = await client.get(f"/api/v1/website-sources/{source_id}/pages")
            assert {page["title"] for page in pages.json()["pages"]} == {"Home", "About"}
    finally:
        if knowledge_base_id is not None:
            await owner_execute(
                "DELETE FROM knowledge_bases WHERE id=%s", uuid.UUID(knowledge_base_id)
            )
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_add_missing_page_queues_discovery_for_same_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("INGESTION_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    get_settings.cache_clear()
    knowledge_base_id: str | None = None
    app = create_app()

    async def authenticated_dashboard_user() -> None:
        return None

    app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            knowledge = await client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Extra page {uuid.uuid4()}", "description": ""},
            )
            knowledge_base_id = knowledge.json()["id"]
            source = await client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/website-sources",
                json={"url": "https://example.com", "page_limit": 10},
            )
            source_id = source.json()["id"]
            first_run_id = source.json()["latest_run"]["id"]
            await owner_execute(
                "UPDATE website_crawl_runs SET status='completed' WHERE id=%s",
                uuid.UUID(first_run_id),
            )
            bad = await client.post(
                f"/api/v1/website-sources/{source_id}/extra-pages",
                json={"url": "https://other.example/stb"},
            )
            assert bad.status_code == 422
            added = await client.post(
                f"/api/v1/website-sources/{source_id}/extra-pages",
                json={"url": "https://example.com/stb"},
            )
            assert added.status_code == 202
            assert added.json()["configuration"]["extra_urls"] == ["https://example.com/stb"]
            assert added.json()["latest_run"]["status"] == "queued"
    finally:
        if knowledge_base_id is not None:
            await owner_execute(
                "DELETE FROM knowledge_bases WHERE id=%s", uuid.UUID(knowledge_base_id)
            )
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_pdf_upload_ingestion_preview_and_reingestion(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from test_pdf_ingestion import make_pdf

    from ragbot.embeddings import EmbeddingResult
    from ragbot.ingestion import ingest_document
    from ragbot.query_embeddings import ActiveEmbeddingSet

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("INGESTION_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path))
    monkeypatch.setenv("PDF_MAX_BYTES", "200000")
    get_settings.cache_clear()

    active_row = await owner_fetchrow("SELECT id FROM embedding_sets WHERE status='active' LIMIT 1")
    created_embedding_set: uuid.UUID | None = None
    if active_row is None:
        created_embedding_set = uuid.uuid4()
        await owner_execute(
            """INSERT INTO embedding_sets (id, provider, model, dimension, status)
            VALUES (%s, 'ollama', 'qwen3-embedding:4b', 1024, 'active')""",
            created_embedding_set,
        )
        active_id = created_embedding_set
    else:
        active_id = uuid.UUID(hex=str(active_row["id"]))
    active = ActiveEmbeddingSet(
        id=active_id, provider="ollama", model="qwen3-embedding:4b", dimension=1024
    )

    class RecordingClient:
        async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
            return EmbeddingResult(
                model=active.model,
                dimensions=active.dimension,
                embeddings=[[0.5] * active.dimension for _ in texts],
            )

    async def fake_active_set(*_: object, **__: object) -> ActiveEmbeddingSet:
        return active

    def fake_client(*_: object, **__: object) -> RecordingClient:
        return RecordingClient()

    monkeypatch.setattr("ragbot.ingestion.load_active_embedding_set", fake_active_set)
    monkeypatch.setattr("ragbot.ingestion.validate_active_embedding_set", lambda *_: None)
    monkeypatch.setattr("ragbot.ingestion.build_embedding_client", fake_client)

    app = create_app()

    async def authenticated_dashboard_user() -> None:
        return None

    app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
    knowledge_base_id: str | None = None
    pdf_bytes = make_pdf(
        [
            ["Ragbot ingests text based PDFs and keeps page numbers for citations."],
            ["The second page explains chunking and overlap behaviour in detail."],
        ]
    )
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            knowledge = await client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"PDF support {uuid.uuid4()}", "description": ""},
            )
            assert knowledge.status_code == 201
            knowledge_base_id = knowledge.json()["id"]
            documents_url = f"/api/v1/knowledge-bases/{knowledge_base_id}/documents"

            invalid = await client.post(
                f"{documents_url}/pdf",
                files={"file": ("notes.txt", b"not a pdf", "text/plain")},
            )
            assert invalid.status_code == 422

            upload = await client.post(
                f"{documents_url}/pdf",
                files={"file": ("Guide.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload.status_code == 202
            uploaded = upload.json()
            assert uploaded["kind"] == "pdf"
            assert uploaded["file_name"] == "Guide.pdf"
            assert uploaded["title"] == "Guide"
            assert uploaded["status"] == "processing"
            document_id = uploaded["id"]

            duplicate = await client.post(
                f"{documents_url}/pdf",
                files={"file": ("Guide-copy.pdf", pdf_bytes, "application/pdf")},
            )
            assert duplicate.status_code == 409
            assert duplicate.json()["detail"]["code"] == "duplicate_document"

            await ingest_document(uuid.UUID(document_id))

            documents = await client.get(documents_url)
            assert documents.status_code == 200
            document = next(item for item in documents.json() if item["id"] == document_id)
            assert document["status"] == "ready"
            assert document["page_count"] == 2
            assert document["processing_error"] is None

            preview = await client.get(f"/api/v1/documents/{document_id}/preview")
            assert preview.status_code == 200
            body = preview.json()
            assert body["kind"] == "pdf"
            assert body["page_count"] == 2
            assert "<!-- page: 1 -->" in body["markdown"]
            assert "<!-- page: 2 -->" in body["markdown"]

            rows = await owner_fetchall(
                """
                SELECT chunk_index, content, page_start, page_end, is_active
                FROM document_chunks WHERE document_id=%s ORDER BY chunk_index
                """,
                uuid.UUID(document_id),
            )
            assert len(rows) == 2
            assert [row["page_start"] for row in rows] == [1, 2]
            assert [row["page_end"] for row in rows] == [1, 2]
            assert all(bool(row["is_active"]) for row in rows)

            reingest = await client.post(f"/api/v1/documents/{document_id}/reingest")
            assert reingest.status_code == 202
            assert reingest.json()["status"] == "processing"
            again = await client.post(f"/api/v1/documents/{document_id}/reingest")
            assert again.status_code == 409

            await ingest_document(uuid.UUID(document_id))
            versions = await owner_fetchall(
                """
                SELECT v.version, count(c.id) AS chunks,
                       min(c.is_active) AS min_active, max(c.is_active) AS max_active
                FROM document_versions v
                LEFT JOIN document_chunks c
                  ON c.document_version_id = v.id
                WHERE v.document_id=%s
                GROUP BY v.version ORDER BY v.version
                """,
                uuid.UUID(document_id),
            )
            assert [
                (row["version"], row["chunks"], row["min_active"], row["max_active"])
                for row in versions
            ] == [(1, 2, 0, 0), (2, 2, 1, 1)]
    finally:
        if knowledge_base_id is not None:
            await owner_execute(
                "DELETE FROM knowledge_bases WHERE id=%s", uuid.UUID(knowledge_base_id)
            )
        if created_embedding_set is not None:
            await owner_execute("DELETE FROM embedding_sets WHERE id=%s", created_embedding_set)
        get_settings.cache_clear()
