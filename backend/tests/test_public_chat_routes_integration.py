import json
import os
import uuid

import httpx
import pytest

import ragbot.public_chat_routes as public_chat_routes
from mysql_helpers import APP_DATABASE_URL, owner_execute
from ragbot.answers import OllamaAnswerClient
from ragbot.auth_routes import require_dashboard_user
from ragbot.main import create_app
from ragbot.retrieval import RetrievedChunk
from ragbot.settings import get_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

APP_URL = APP_DATABASE_URL


@pytest.mark.asyncio
async def test_public_chat_streams_and_enforces_the_deployment_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    get_settings.cache_clear()
    chatbot_id: str | None = None
    knowledge_base_id: str | None = None
    answer_requests: list[dict[str, object]] = []

    async def fake_retrieve(*args: object, **kwargs: object) -> list[RetrievedChunk]:
        return [
            RetrievedChunk(
                chunk_id=uuid.uuid4(),
                document_id=uuid.uuid4(),
                document_title="Support",
                source_url="https://example.com/support",
                section_heading=None,
                chunk_index=0,
                content="The support desk is open from nine until five.",
                distance=0.2,
                similarity=0.8,
            )
        ]

    def answer_handler(request: httpx.Request) -> httpx.Response:
        answer_requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            content=(
                b'{"message":{"content":"The support desk is open "},"done":false}\n'
                b'{"message":{"content":"from nine until five."},"done":false}\n'
                b'{"message":{"content":""},"done":true}\n'
            ),
        )

    monkeypatch.setattr(public_chat_routes, "retrieve", fake_retrieve)
    try:
        app = create_app()

        async def authenticated_dashboard_user() -> None:
            return None

        app.dependency_overrides[require_dashboard_user] = authenticated_dashboard_user
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.MockTransport(answer_handler)) as answer_http,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            app.state.answer_client = OllamaAnswerClient(answer_http, get_settings())
            knowledge = await client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Public chat {uuid.uuid4()}", "description": "Test"},
            )
            assert knowledge.status_code == 201
            knowledge_base_id = knowledge.json()["id"]
            chatbot_name = f"Public assistant {uuid.uuid4()}"
            chatbot = await client.post(
                "/api/v1/chatbots",
                json={
                    "name": chatbot_name,
                    "knowledge_base_id": knowledge_base_id,
                    "configuration": {
                        "system_prompt": "Answer only from supplied knowledge.",
                        "welcome_message": "Ask a question.",
                        "fallback_message": "I could not find that.",
                        "temperature": 0.2,
                        "max_output_tokens": 64,
                    },
                },
            )
            assert chatbot.status_code == 201
            chatbot_id = chatbot.json()["id"]
            deployment = await client.post(
                "/api/v1/deployments",
                json={
                    "chatbot_id": chatbot_id,
                    "name": "Public website",
                    "allowed_origins": ["https://allowed.example"],
                },
            )
            assert deployment.status_code == 201
            public_key = deployment.json()["public_key"]
            endpoint = f"/api/v1/public/deployments/{public_key}/chat"
            config_endpoint = f"/api/v1/public/deployments/{public_key}/config"

            config = await client.get(
                config_endpoint, headers={"Origin": "https://allowed.example"}
            )
            assert config.status_code == 200
            assert config.json() == {"name": chatbot_name}
            assert config.headers["access-control-allow-origin"] == "https://allowed.example"

            config_via_referer = await client.get(
                config_endpoint,
                headers={"Referer": "https://allowed.example/widget/"},
            )
            assert config_via_referer.status_code == 200
            assert config_via_referer.json() == {"name": chatbot_name}

            denied_config = await client.get(
                config_endpoint, headers={"Origin": "https://denied.example"}
            )
            assert denied_config.status_code == 403

            unauthenticated_config = await client.get(config_endpoint)
            assert unauthenticated_config.status_code == 403

            missing_config = await client.get(
                "/api/v1/public/deployments/missing-key/config",
                headers={"Origin": "https://allowed.example"},
            )
            assert missing_config.status_code == 404

            renamed_name = f"Renamed assistant {uuid.uuid4()}"
            renamed = await client.patch(
                f"/api/v1/chatbots/{chatbot_id}",
                json={"name": renamed_name},
            )
            assert renamed.status_code == 200
            renamed_config = await client.get(
                config_endpoint, headers={"Origin": "https://allowed.example"}
            )
            assert renamed_config.status_code == 200
            assert renamed_config.json() == {"name": renamed_name}

            preflight = await client.options(
                endpoint, headers={"Origin": "https://allowed.example"}
            )
            assert preflight.status_code == 204
            assert preflight.headers["access-control-allow-origin"] == "https://allowed.example"

            denied = await client.post(
                endpoint,
                headers={"Origin": "https://denied.example"},
                json={"question": "When is support open?"},
            )
            assert denied.status_code == 403

            response = await client.post(
                endpoint,
                headers={"Origin": "https://allowed.example"},
                json={"question": "When is support open?"},
            )
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            assert response.headers["access-control-allow-origin"] == "https://allowed.example"
            assert 'event: token\ndata: {"text":"The support desk is open "}' in response.text
            assert 'event: token\ndata: {"text":"from nine until five."}' in response.text
            assert "event: done" in response.text
            assert len(answer_requests) == 1
            assert "The support desk is open from nine until five." in str(
                answer_requests[0]["messages"]
            )

            small_talk = await client.post(
                endpoint,
                headers={"Origin": "https://allowed.example"},
                json={"question": "How are you?"},
            )
            assert small_talk.status_code == 200
            assert 'event: token\ndata: {"text":"I could not find that."}' in small_talk.text
            assert "event: done" in small_talk.text
            assert len(answer_requests) == 1

            async def empty_retrieve(*args: object, **kwargs: object) -> list[RetrievedChunk]:
                return []

            monkeypatch.setattr(public_chat_routes, "retrieve", empty_retrieve)
            fallback = await client.post(
                endpoint,
                headers={"Origin": "https://allowed.example"},
                json={"question": "What is not in the knowledge base?"},
            )
            assert fallback.status_code == 200
            assert 'event: token\ndata: {"text":"I could not find that."}' in fallback.text
            assert "event: done" in fallback.text
            assert len(answer_requests) == 1
    finally:
        if chatbot_id is not None:
            await owner_execute("DELETE FROM chatbots WHERE id=%s", uuid.UUID(chatbot_id))
        if knowledge_base_id is not None:
            await owner_execute(
                "DELETE FROM knowledge_bases WHERE id=%s",
                uuid.UUID(knowledge_base_id),
            )
        get_settings.cache_clear()
