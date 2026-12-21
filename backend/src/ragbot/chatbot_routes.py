import secrets
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.dependencies import database_session
from ragbot.models import Chatbot, Deployment, KnowledgeBase
from ragbot.prompt import DEFAULT_FALLBACK_MESSAGE, normalize_fallback_message

router = APIRouter(prefix="/api/v1", tags=["chatbots"])
Database = Annotated[AsyncSession, Depends(database_session)]


class ChatbotConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: Literal["light", "dark"] = "light"
    system_prompt: Annotated[str, Field(min_length=1, max_length=12_000)] = (
        "Answer using only the supplied knowledge. Cite sources and say when the answer is unknown."
    )
    welcome_message: Annotated[str, Field(max_length=2_000)] = "How can we help?"
    fallback_message: Annotated[str, Field(min_length=1, max_length=2_000)] = (
        DEFAULT_FALLBACK_MESSAGE
    )
    temperature: Annotated[float, Field(ge=0, le=2)] = 0.2
    max_output_tokens: Annotated[int, Field(ge=1, le=2_048)] = 512

    @field_validator("fallback_message")
    @classmethod
    def normalize_old_fallback(cls, value: str) -> str:
        return normalize_fallback_message(value)


class ChatbotCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    knowledge_base_id: uuid.UUID
    description: Annotated[str, Field(max_length=5_000)] = ""
    configuration: ChatbotConfiguration = Field(default_factory=ChatbotConfiguration)


class ChatbotUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    knowledge_base_id: uuid.UUID | None = None
    description: Annotated[str | None, Field(max_length=5_000)] = None
    configuration: ChatbotConfiguration | None = None


class ChatbotResponse(BaseModel):
    id: uuid.UUID
    name: str
    knowledge_base_id: uuid.UUID | None
    description: str
    status: str
    configuration: ChatbotConfiguration
    created_at: datetime
    updated_at: datetime


class DeploymentCreate(BaseModel):
    chatbot_id: uuid.UUID
    name: Annotated[str, Field(min_length=1, max_length=200)]
    allowed_origins: Annotated[list[str], Field(max_length=20)] = Field(default_factory=list)

    @field_validator("allowed_origins")
    @classmethod
    def validate_origins(cls, values: list[str]) -> list[str]:
        return _normalize_origins(values)


class DeploymentUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    status: Literal["active", "disabled"] | None = None
    allowed_origins: Annotated[list[str] | None, Field(max_length=20)] = None

    @field_validator("allowed_origins")
    @classmethod
    def validate_origins(cls, values: list[str] | None) -> list[str] | None:
        return _normalize_origins(values) if values is not None else None


class DeploymentResponse(BaseModel):
    id: uuid.UUID
    chatbot_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str
    public_key: str
    status: str
    allowed_origins: list[str]
    created_at: datetime
    updated_at: datetime


def _normalize_origins(values: list[str]) -> list[str]:
    origins: list[str] = []
    for value in values:
        parts = urlsplit(value.strip())
        if (
            parts.scheme not in {"http", "https"}
            or not parts.netloc
            or parts.username is not None
            or parts.password is not None
            or parts.path not in {"", "/"}
            or parts.query
            or parts.fragment
        ):
            raise ValueError("allowed origins must be HTTP(S) origins without paths")
        origins.append(f"{parts.scheme.lower()}://{parts.netloc.lower()}")
    return list(dict.fromkeys(origins))


def _conflict(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


async def _chatbot(session: AsyncSession, chatbot_id: uuid.UUID, *, lock: bool = False) -> Chatbot:
    statement = select(Chatbot).where(Chatbot.id == chatbot_id, Chatbot.status == "active")
    if lock:
        statement = statement.with_for_update()
    chatbot = await session.scalar(statement)
    if chatbot is None:
        raise HTTPException(status_code=404, detail="Chatbot not found.")
    return chatbot


async def _active_knowledge_base(session: AsyncSession, knowledge_base_id: uuid.UUID) -> None:
    exists = await session.scalar(
        select(KnowledgeBase.id).where(
            KnowledgeBase.id == knowledge_base_id, KnowledgeBase.status == "active"
        )
    )
    if exists is None:
        raise HTTPException(status_code=422, detail="Knowledge base not found or inactive.")


def _chatbot_response(chatbot: Chatbot) -> ChatbotResponse:
    return ChatbotResponse(
        id=chatbot.id,
        name=chatbot.name,
        knowledge_base_id=chatbot.knowledge_base_id,
        description=chatbot.description,
        status=chatbot.status,
        configuration=ChatbotConfiguration.model_validate(chatbot.configuration),
        created_at=chatbot.created_at,
        updated_at=chatbot.updated_at,
    )


async def _deployment_response(session: AsyncSession, deployment: Deployment) -> DeploymentResponse:
    knowledge_base_id = await session.scalar(
        select(Chatbot.knowledge_base_id).where(Chatbot.id == deployment.chatbot_id)
    )
    if knowledge_base_id is None:
        raise _conflict("chatbot_has_no_knowledge_base", "Assign a knowledge base first.")
    return DeploymentResponse(
        id=deployment.id,
        chatbot_id=deployment.chatbot_id,
        knowledge_base_id=knowledge_base_id,
        name=deployment.name,
        public_key=deployment.public_key,
        status=deployment.status,
        allowed_origins=deployment.allowed_origins,
        created_at=deployment.created_at,
        updated_at=deployment.updated_at,
    )


@router.get("/chatbots", response_model=list[ChatbotResponse])
async def list_chatbots(session: Database) -> list[ChatbotResponse]:
    chatbots = list(
        (
            await session.scalars(
                select(Chatbot).where(Chatbot.status == "active").order_by(Chatbot.name)
            )
        ).all()
    )
    return [_chatbot_response(chatbot) for chatbot in chatbots]


@router.post("/chatbots", response_model=ChatbotResponse, status_code=201)
async def create_chatbot(payload: ChatbotCreate, session: Database) -> ChatbotResponse:
    await _active_knowledge_base(session, payload.knowledge_base_id)
    chatbot = Chatbot(
        name=payload.name.strip(),
        knowledge_base_id=payload.knowledge_base_id,
        description=payload.description.strip(),
        configuration=payload.configuration.model_dump(mode="json"),
    )
    try:
        async with session.begin_nested():
            session.add(chatbot)
            await session.flush()
    except IntegrityError as exc:
        raise _conflict(
            "duplicate_chatbot_name", "A chatbot with this name already exists."
        ) from exc
    await session.refresh(chatbot)
    return _chatbot_response(chatbot)


@router.get("/chatbots/{chatbot_id}", response_model=ChatbotResponse)
async def get_chatbot(chatbot_id: uuid.UUID, session: Database) -> ChatbotResponse:
    return _chatbot_response(await _chatbot(session, chatbot_id))


@router.patch("/chatbots/{chatbot_id}", response_model=ChatbotResponse)
async def update_chatbot(
    chatbot_id: uuid.UUID, payload: ChatbotUpdate, session: Database
) -> ChatbotResponse:
    chatbot = await _chatbot(session, chatbot_id, lock=True)
    if payload.name is not None:
        chatbot.name = payload.name.strip()
    if payload.description is not None:
        chatbot.description = payload.description.strip()
    if payload.configuration is not None:
        chatbot.configuration = payload.configuration.model_dump(mode="json")
    if payload.knowledge_base_id is not None:
        await _active_knowledge_base(session, payload.knowledge_base_id)
        chatbot.knowledge_base_id = payload.knowledge_base_id
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise _conflict(
            "duplicate_chatbot_name", "A chatbot with this name already exists."
        ) from exc
    await session.refresh(chatbot)
    return _chatbot_response(chatbot)


@router.delete("/chatbots/{chatbot_id}", status_code=204)
async def archive_chatbot(chatbot_id: uuid.UUID, session: Database) -> Response:
    chatbot = await _chatbot(session, chatbot_id, lock=True)
    chatbot.status = "archived"
    await session.execute(
        update(Deployment)
        .where(Deployment.chatbot_id == chatbot.id, Deployment.status != "archived")
        .values(status="archived")
    )
    return Response(status_code=204)


@router.get("/deployments", response_model=list[DeploymentResponse])
async def list_deployments(session: Database) -> list[DeploymentResponse]:
    deployments = list(
        (
            await session.scalars(
                select(Deployment).where(Deployment.status != "archived").order_by(Deployment.name)
            )
        ).all()
    )
    return [await _deployment_response(session, deployment) for deployment in deployments]


@router.post("/deployments", response_model=DeploymentResponse, status_code=201)
async def create_deployment(payload: DeploymentCreate, session: Database) -> DeploymentResponse:
    chatbot = await _chatbot(session, payload.chatbot_id)
    if chatbot.knowledge_base_id is None:
        raise _conflict("chatbot_has_no_knowledge_base", "Assign a knowledge base first.")
    existing = await session.scalar(
        select(Deployment.id).where(
            Deployment.chatbot_id == chatbot.id, Deployment.status != "archived"
        )
    )
    if existing is not None:
        raise _conflict("deployment_exists", "This chatbot already has a website deployment.")
    deployment = Deployment(
        chatbot_id=chatbot.id,
        name=payload.name.strip(),
        public_key=secrets.token_urlsafe(24),
        allowed_origins=payload.allowed_origins,
    )
    session.add(deployment)
    await session.flush()
    return await _deployment_response(session, deployment)


@router.get("/deployments/{deployment_id}", response_model=DeploymentResponse)
async def get_deployment(deployment_id: uuid.UUID, session: Database) -> DeploymentResponse:
    deployment = await session.scalar(
        select(Deployment).where(Deployment.id == deployment_id, Deployment.status != "archived")
    )
    if deployment is None:
        raise HTTPException(status_code=404, detail="Deployment not found.")
    return await _deployment_response(session, deployment)


@router.patch("/deployments/{deployment_id}", response_model=DeploymentResponse)
async def update_deployment(
    deployment_id: uuid.UUID, payload: DeploymentUpdate, session: Database
) -> DeploymentResponse:
    deployment = await session.scalar(
        select(Deployment)
        .where(Deployment.id == deployment_id, Deployment.status != "archived")
        .with_for_update()
    )
    if deployment is None:
        raise HTTPException(status_code=404, detail="Deployment not found.")
    if payload.name is not None:
        deployment.name = payload.name.strip()
    if payload.status is not None:
        deployment.status = payload.status
    if payload.allowed_origins is not None:
        deployment.allowed_origins = payload.allowed_origins
    await session.flush()
    await session.refresh(deployment)
    return await _deployment_response(session, deployment)


@router.delete("/deployments/{deployment_id}", status_code=204)
async def archive_deployment(deployment_id: uuid.UUID, session: Database) -> Response:
    deployment = await session.scalar(
        select(Deployment)
        .where(Deployment.id == deployment_id, Deployment.status != "archived")
        .with_for_update()
    )
    if deployment is None:
        raise HTTPException(status_code=404, detail="Deployment not found.")
    deployment.status = "archived"
    return Response(status_code=204)
