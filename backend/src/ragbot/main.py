import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request, Response, status
from sqlalchemy.ext.asyncio import async_sessionmaker

from ragbot.answers import OllamaAnswerClient
from ragbot.auth_routes import require_dashboard_user
from ragbot.auth_routes import router as auth_router
from ragbot.chatbot_routes import router as chatbot_router
from ragbot.database import create_engine
from ragbot.embeddings import OllamaEmbeddingClient
from ragbot.knowledge_routes import router as knowledge_router
from ragbot.logging import configure_logging
from ragbot.public_chat_routes import router as public_chat_router
from ragbot.settings import get_settings
from ragbot.website_ingestion import WebsiteIngestionService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with (
        httpx.AsyncClient(timeout=settings.website_fetch_timeout_seconds) as website_client,
        httpx.AsyncClient(timeout=settings.ollama_embedding_timeout_seconds) as embedding_client,
        httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as answer_http_client,
    ):
        app.state.website_ingestion = WebsiteIngestionService(
            website_client,
            jina_api_key=settings.jina_api_key,
            jina_reader_base_url=settings.jina_reader_base_url,
        )
        app.state.embedding_client = OllamaEmbeddingClient(
            embedding_client,
            base_url=settings.ollama_base_url,
            model=settings.ollama_embedding_model,
            dimensions=settings.embedding_dimension,
            batch_size=settings.ollama_embedding_batch_size,
        )
        app.state.embedding_http_client = embedding_client
        app.state.answer_client = OllamaAnswerClient(answer_http_client, settings)
        yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Ragbot API", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response: Response
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error", extra={"request_id": request_id})
            response = Response(status_code=500, content="Internal server error")
        response.headers["x-request-id"] = request_id
        return response

    @app.get("/api/v1/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/health/ready")
    async def ready() -> Response:
        current = get_settings()
        if not current.readiness_check_dependencies:
            return Response(content='{"status":"ok"}', media_type="application/json")
        return Response(
            content='{"status":"not_ready","reason":"dependency checks are not configured"}',
            media_type="application/json",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    app.include_router(auth_router)
    app.include_router(public_chat_router)
    dashboard_dependencies = [Depends(require_dashboard_user)]
    app.include_router(chatbot_router, dependencies=dashboard_dependencies)
    app.include_router(knowledge_router, dependencies=dashboard_dependencies)
    return app


app = create_app()
