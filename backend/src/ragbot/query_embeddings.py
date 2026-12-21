"""Resolve the active embedding set and embed visitor questions with it."""

import uuid
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.embeddings import EmbeddingError, OllamaEmbeddingClient
from ragbot.models import EmbeddingSet
from ragbot.settings import Settings, get_settings

PROVIDER = "ollama"


@dataclass(frozen=True)
class ActiveEmbeddingSet:
    id: uuid.UUID
    provider: str
    model: str
    dimension: int


async def load_active_embedding_set(session: AsyncSession) -> ActiveEmbeddingSet:
    row = await session.scalar(select(EmbeddingSet).where(EmbeddingSet.status == "active"))
    if row is None:
        raise EmbeddingError(
            "No embedding set is active. Run the embedding rebuild before answering questions.",
            503,
        )
    return ActiveEmbeddingSet(
        id=row.id, provider=row.provider, model=row.model, dimension=row.dimension
    )


def validate_active_embedding_set(active: ActiveEmbeddingSet, settings: Settings) -> None:
    if active.provider != PROVIDER:
        raise EmbeddingError(
            f"The active embedding set uses provider '{active.provider}', but this "
            f"deployment embeds with '{PROVIDER}'. Rebuild the embedding set.",
            503,
        )
    if active.model != settings.ollama_embedding_model:
        raise EmbeddingError(
            f"The active embedding set uses model '{active.model}', but "
            f"OLLAMA_EMBEDDING_MODEL is '{settings.ollama_embedding_model}'. "
            "Documents and questions must share one model.",
            503,
        )
    if active.dimension != settings.embedding_dimension:
        raise EmbeddingError(
            f"The active embedding set stores {active.dimension}-dimensional vectors, but "
            f"EMBEDDING_DIMENSION is {settings.embedding_dimension}.",
            503,
        )


def build_embedding_client(
    client: httpx.AsyncClient,
    active: ActiveEmbeddingSet,
    settings: Settings,
) -> OllamaEmbeddingClient:
    return OllamaEmbeddingClient(
        client,
        base_url=settings.ollama_base_url,
        model=active.model,
        dimensions=active.dimension,
        batch_size=settings.ollama_embedding_batch_size,
    )


async def embed_question(
    session: AsyncSession,
    question: str,
    *,
    client: httpx.AsyncClient | None = None,
    settings: Settings | None = None,
) -> list[float]:
    """Embed one visitor question with the same set that embedded the chunks."""
    active = await load_active_embedding_set(session)
    current = settings or get_settings()
    validate_active_embedding_set(active, current)
    if client is None:
        async with httpx.AsyncClient(timeout=current.ollama_embedding_timeout_seconds) as owned:
            return await embed_question(session, question, client=owned, settings=current)
    vector = await build_embedding_client(client, active, current).embed_query(question)
    if len(vector) != active.dimension:
        raise EmbeddingError(
            "Ollama returned a question vector with unexpected dimensions: "
            f"expected {active.dimension}, got {len(vector)}.",
            502,
        )
    return vector
