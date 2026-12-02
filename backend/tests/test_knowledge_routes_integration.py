import os
import uuid

import asyncpg
import httpx
import pytest

from ragbot.auth_routes import require_dashboard_user
from ragbot.main import create_app
from ragbot.settings import get_settings
from ragbot.storage import get_text_storage

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

OWNER_URL = os.getenv(
    "TEST_OWNER_DATABASE_URL",
    "postgresql://ragbot_owner:ragbot_owner@127.0.0.1:15432/ragbot",
)
APP_URL = os.getenv(
    "TEST_APP_DATABASE_URL",
    "postgresql+asyncpg://ragbot_app:ragbot_app@127.0.0.1:15432/ragbot",
)


async def _owner_execute(statement: str, *arguments: object) -> None:
    connection = await asyncpg.connect(OWNER_URL)
    try:
        await connection.execute(statement, *arguments)
    finally:
        await connection.close()


async def _stage_page(
    discovery_run_id: uuid.UUID,
    source_id: uuid.UUID,
    page_id: uuid.UUID,
) -> None:
    connection = await asyncpg.connect(OWNER_URL)
    try:
        async with connection.transaction():
            await connection.execute(
                "UPDATE website_crawl_runs SET status='completed' WHERE id=$1",
                discovery_run_id,
            )
            await connection.execute(
                "UPDATE website_sources SET status='awaiting_selection' WHERE id=$1",
                source_id,
            )
            await connection.execute(
                """INSERT INTO website_source_pages
                (id, website_source_id, canonical_url, title,
                 selected, discovery_status, change_kind, snapshot_key, content_hash)
                VALUES ($1,$2,'https://example.com/help','Help',false,'discovered','new',
                        'website/source/page.md', repeat('a', 64))""",
                page_id,
                source_id,
            )
    finally:
        await connection.close()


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
            await _owner_execute(
                "DELETE FROM knowledge_bases WHERE id=$1", uuid.UUID(knowledge_base_id)
            )
        get_settings.cache_clear()
