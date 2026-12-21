import httpx
import pytest

from ragbot.main import app


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


@pytest.mark.asyncio
async def test_liveness_returns_ok() -> None:
    async with _client() as client:
        response = await client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_request_id_is_preserved() -> None:
    async with _client() as client:
        response = await client.get("/api/v1/health/live", headers={"x-request-id": "test-request"})
    assert response.headers["x-request-id"] == "test-request"


@pytest.mark.asyncio
async def test_openapi_exposes_lean_mvp_routes_only() -> None:
    async with _client() as client:
        response = await client.get("/openapi.json")
    paths = response.json()["paths"]
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/auth/me" in paths
    assert "/api/v1/auth/logout" in paths
    assert "/api/v1/chatbots" in paths
    assert "/api/v1/deployments" in paths
    assert "/api/v1/public/deployments/{public_key}/chat" in paths
    assert "/api/v1/knowledge-bases" in paths
    assert "/api/v1/knowledge-bases/{knowledge_base_id}/website-sources" in paths
    assert "/api/v1/website-sources/{source_id}/discoveries" in paths
    assert "/api/v1/website-sources/{source_id}/ingestions" in paths
    assert "/api/v1/website-sources/{source_id}" in paths
    assert "/api/v1/embeddings" not in paths
    assert "/api/v1/websites/discover" not in paths
    assert "/metrics" not in paths
    assert "/api/v1/chatbots/{chatbot_id}/publish" not in paths
