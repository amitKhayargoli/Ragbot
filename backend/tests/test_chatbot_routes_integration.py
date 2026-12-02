import os
import uuid

import asyncpg
import httpx
import pytest

from ragbot.auth_routes import require_dashboard_user
from ragbot.main import create_app
from ragbot.settings import get_settings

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


async def _owner_execute(statement: str, *arguments: object) -> str:
    connection = await asyncpg.connect(OWNER_URL)
    try:
        return await connection.execute(statement, *arguments)
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_single_knowledge_base_chatbot_and_deployment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    get_settings.cache_clear()
    chatbot_id: str | None = None
    knowledge_ids: list[str] = []
    try:
        app = create_app()

        async def authenticated_dashboard_user() -> None:
            return None

        app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            for name in ("Support", "Products"):
                response = await client.post(
                    "/api/v1/knowledge-bases",
                    json={"name": name, "description": f"{name} content"},
                )
                assert response.status_code == 201
                knowledge_ids.append(response.json()["id"])

            created = await client.post(
                "/api/v1/chatbots",
                json={
                    "name": "Website assistant",
                    "description": "Public support chatbot",
                    "knowledge_base_id": knowledge_ids[0],
                },
            )
            assert created.status_code == 201
            chatbot_id = created.json()["id"]
            assert created.json()["knowledge_base_id"] == knowledge_ids[0]

            updated = await client.patch(
                f"/api/v1/chatbots/{chatbot_id}",
                json={
                    "knowledge_base_id": knowledge_ids[1],
                    "configuration": {
                        "system_prompt": "Answer product questions using supplied knowledge.",
                        "welcome_message": "Ask about a product.",
                        "fallback_message": "I do not know from the product documentation.",
                        "temperature": 0.1,
                        "max_output_tokens": 256,
                    },
                },
            )
            assert updated.status_code == 200
            assert updated.json()["knowledge_base_id"] == knowledge_ids[1]

            deployment = await client.post(
                "/api/v1/deployments",
                json={
                    "chatbot_id": chatbot_id,
                    "name": "World TV website",
                    "allowed_origins": ["https://worldtvgo.com/"],
                },
            )
            assert deployment.status_code == 201
            assert deployment.json()["knowledge_base_id"] == knowledge_ids[1]
            assert deployment.json()["allowed_origins"] == ["https://worldtvgo.com"]

            duplicate = await client.post(
                "/api/v1/deployments",
                json={"chatbot_id": chatbot_id, "name": "Second deployment"},
            )
            assert duplicate.status_code == 409
            assert duplicate.json()["detail"]["code"] == "deployment_exists"

            response = await client.get(f"/api/v1/chatbots/{chatbot_id}")
            assert response.status_code == 200
    finally:
        if chatbot_id is not None:
            await _owner_execute("DELETE FROM chatbots WHERE id=$1", uuid.UUID(chatbot_id))
        for knowledge_id in knowledge_ids:
            await _owner_execute(
                "DELETE FROM knowledge_bases WHERE id=$1",
                uuid.UUID(knowledge_id),
            )
        get_settings.cache_clear()
