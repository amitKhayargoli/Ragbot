"""Public, origin-restricted streaming chat endpoint."""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.answers import AnswerError, OllamaAnswerClient
from ragbot.dependencies import database_session
from ragbot.embeddings import EmbeddingError
from ragbot.models import Chatbot, Deployment, KnowledgeBase
from ragbot.prompt import ChatMessage, PromptConfig, build_prompt, is_small_talk_question
from ragbot.retrieval import (
    RetrievalError,
    RetrievedChunk,
    is_general_contact_question,
    is_general_service_question,
    retrieve,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/public", tags=["public-chat"])
Database = Annotated[AsyncSession, Depends(database_session)]

VISITOR_ERROR = "We’re having trouble answering right now. Please try again shortly."


def _contact_context(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    contact_pages = [
        chunk
        for chunk in chunks
        if "contact" in chunk.document_title.lower()
        or "contact" in urlsplit(chunk.source_url or "").path.lower()
    ]
    if not contact_pages:
        return chunks
    details = [
        replace(chunk, content=chunk.content.split("License and Qualification", 1)[0].strip())
        for chunk in contact_pages
        if "@" in chunk.content
        or "phone" in chunk.content.lower()
        or "address" in chunk.content.lower()
    ]
    return details or contact_pages


def _service_context(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    return [chunk for chunk in chunks if chunk.content.count("] ( https") < 2]


class PublicHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(min_length=1, max_length=8_000)]


class PublicChatRequest(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=2_000)]
    history: list[PublicHistoryMessage] = Field(default_factory=list, max_length=12)


class PublicChatbotConfig(BaseModel):
    name: str


def _normalize_origin(raw: str) -> str:
    parts = urlsplit(raw)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise HTTPException(status_code=403, detail="This website is not allowed.")
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _request_origin(request: Request) -> str:
    return _normalize_origin(request.headers.get("origin", "").strip())


def _config_request_origin(request: Request) -> str:
    origin = request.headers.get("origin", "").strip()
    if origin:
        return _normalize_origin(origin)
    referer = request.headers.get("referer", "").strip()
    if referer:
        parts = urlsplit(referer)
        if (
            parts.scheme in {"http", "https"}
            and parts.netloc
            and parts.username is None
            and parts.password is None
        ):
            return f"{parts.scheme.lower()}://{parts.netloc.lower()}"
    raise HTTPException(status_code=403, detail="This website is not allowed.")


def _cors_headers(origin: str) -> dict[str, str]:
    return {
        "Access-Control-Allow-Origin": origin,
        "Cache-Control": "no-store",
        "Vary": "Origin",
    }


async def _resolve_chatbot(
    session: AsyncSession,
    *,
    public_key: str,
    origin: str,
) -> Chatbot:
    row = (
        await session.execute(
            select(Deployment, Chatbot)
            .join(Chatbot, Chatbot.id == Deployment.chatbot_id)
            .join(KnowledgeBase, KnowledgeBase.id == Chatbot.knowledge_base_id)
            .where(
                Deployment.public_key == public_key,
                Deployment.status == "active",
                Chatbot.status == "active",
                KnowledgeBase.status == "active",
            )
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Chatbot not found.")
    deployment, chatbot = row
    if origin not in deployment.allowed_origins:
        raise HTTPException(status_code=403, detail="This website is not allowed.")
    return chatbot


def _event(name: str, payload: dict[str, str] | None = None) -> bytes:
    data = json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":"))
    return f"event: {name}\ndata: {data}\n\n".encode()


async def _fallback_stream(message: str) -> AsyncIterator[bytes]:
    yield _event("token", {"text": message})
    yield _event("done")


async def _answer_stream(
    client: OllamaAnswerClient,
    *,
    messages: tuple[ChatMessage, ...],
    temperature: float,
    max_output_tokens: int,
) -> AsyncIterator[bytes]:
    try:
        async for text in client.stream_answer(
            messages,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        ):
            yield _event("token", {"text": text})
    except AnswerError:
        logger.exception("Public answer stream failed")
        yield _event("error", {"message": VISITOR_ERROR})
        return
    yield _event("done")


@router.get("/deployments/{public_key}/config", response_model=PublicChatbotConfig)
async def public_chatbot_config(
    public_key: str,
    request: Request,
    session: Database,
) -> Response:
    origin = _config_request_origin(request)
    chatbot = await _resolve_chatbot(session, public_key=public_key, origin=origin)
    payload = PublicChatbotConfig(name=chatbot.name).model_dump_json()
    return Response(
        content=payload,
        media_type="application/json",
        headers={**_cors_headers(origin), "Access-Control-Allow-Methods": "GET, OPTIONS"},
    )


@router.options("/deployments/{public_key}/config", status_code=204)
async def public_chatbot_config_preflight(
    public_key: str,
    request: Request,
    session: Database,
) -> Response:
    origin = _config_request_origin(request)
    await _resolve_chatbot(session, public_key=public_key, origin=origin)
    headers = _cors_headers(origin)
    headers.update(
        {
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Max-Age": "600",
        }
    )
    return Response(status_code=204, headers=headers)


@router.options("/deployments/{public_key}/chat", status_code=204)
async def public_chat_preflight(
    public_key: str,
    request: Request,
    session: Database,
) -> Response:
    origin = _request_origin(request)
    await _resolve_chatbot(session, public_key=public_key, origin=origin)
    headers = _cors_headers(origin)
    headers.update(
        {
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Max-Age": "600",
        }
    )
    return Response(status_code=204, headers=headers)


@router.post("/deployments/{public_key}/chat")
async def public_chat(
    public_key: str,
    payload: PublicChatRequest,
    request: Request,
    session: Database,
) -> StreamingResponse:
    origin = _request_origin(request)
    chatbot = await _resolve_chatbot(session, public_key=public_key, origin=origin)
    question = " ".join(payload.question.split())
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty.")
    if chatbot.knowledge_base_id is None:
        raise HTTPException(status_code=404, detail="Chatbot not found.")

    config = PromptConfig.from_mapping(chatbot.configuration)
    headers = _cors_headers(origin)
    headers["X-Accel-Buffering"] = "no"
    if is_small_talk_question(question):
        return StreamingResponse(
            _fallback_stream(config.fallback_message),
            media_type="text/event-stream",
            headers=headers,
        )

    embedding_http_client = getattr(request.app.state, "embedding_http_client", None)
    if not isinstance(embedding_http_client, httpx.AsyncClient):
        raise HTTPException(status_code=503, detail=VISITOR_ERROR)
    try:
        contact_question = is_general_contact_question(question)
        service_question = is_general_service_question(question)
        chunks = await retrieve(
            session,
            knowledge_base_id=chatbot.knowledge_base_id,
            question=question,
            limit=20 if contact_question else 8 if service_question else None,
            http_client=embedding_http_client,
        )
        if contact_question:
            chunks = _contact_context(chunks)
        elif service_question:
            chunks = _service_context(chunks)
    except (EmbeddingError, RetrievalError):
        logger.exception("Public retrieval failed")
        raise HTTPException(status_code=503, detail=VISITOR_ERROR) from None

    prompt = build_prompt(
        config=config,
        question=question,
        chunks=chunks,
        history=[ChatMessage(role=item.role, content=item.content) for item in payload.history],
    )
    if prompt.fallback_only:
        stream = _fallback_stream(prompt.fallback_message)
    else:
        answer_client = getattr(request.app.state, "answer_client", None)
        if not isinstance(answer_client, OllamaAnswerClient):
            raise HTTPException(status_code=503, detail=VISITOR_ERROR)
        stream = _answer_stream(
            answer_client,
            messages=prompt.messages,
            temperature=config.temperature,
            max_output_tokens=config.max_output_tokens,
        )
    return StreamingResponse(stream, media_type="text/event-stream", headers=headers)
