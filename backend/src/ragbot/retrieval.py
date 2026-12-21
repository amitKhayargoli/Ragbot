"""Closest-chunk retrieval over MySQL 9 VECTOR embeddings.

Only the single active embedding set is searched, and only inside the requested
knowledge base. Similarity is computed with cosine distance in the API process
from MySQL VECTOR_TO_STRING output, and nothing here generates answers.
"""

import math
import re
import uuid
from dataclasses import dataclass

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.models import ChunkEmbedding, Document, DocumentChunk
from ragbot.query_embeddings import embed_question, load_active_embedding_set
from ragbot.settings import Settings, get_settings
from ragbot.vector import parse_vector

MAX_RESULT_CEILING = 50
_SERVICE_OVERVIEW_QUERY = re.compile(r"\bservices?\b", re.IGNORECASE)
_BROAD_SERVICE_INTENT = re.compile(
    r"\b(?:learn about|available|offered|offer|provide|provided|here)\b", re.IGNORECASE
)
_GENERAL_SERVICE_WORDS = frozenset(
    {
        "a",
        "about",
        "all",
        "are",
        "available",
        "can",
        "company",
        "do",
        "does",
        "here",
        "i",
        "is",
        "learn",
        "me",
        "of",
        "offer",
        "offered",
        "offers",
        "our",
        "provide",
        "provided",
        "provides",
        "service",
        "services",
        "the",
        "this",
        "types",
        "us",
        "we",
        "what",
        "which",
        "you",
        "your",
    }
)
_FEATURES_QUERY = re.compile(
    r"\b(?:feature|features|capabilit(?:y|ies)|specification|specifications|hardware|"
    r"what can .* do|how does .* work)\b",
    re.IGNORECASE,
)
_PRICING_QUERY = re.compile(
    r"\b(?:price|prices|pricing|plan|plans|cost|costs|fee|fees|how much|subscription)\b",
    re.IGNORECASE,
)
_GENERAL_PRICING_WORDS = frozenset(
    {
        "a",
        "about",
        "all",
        "and",
        "are",
        "available",
        "can",
        "company",
        "cost",
        "costs",
        "do",
        "does",
        "fee",
        "fees",
        "for",
        "get",
        "how",
        "i",
        "info",
        "information",
        "is",
        "it",
        "list",
        "me",
        "much",
        "my",
        "of",
        "offer",
        "offered",
        "offers",
        "our",
        "plan",
        "plans",
        "please",
        "price",
        "prices",
        "pricing",
        "provide",
        "provided",
        "provides",
        "show",
        "subscription",
        "subscriptions",
        "tell",
        "the",
        "this",
        "types",
        "us",
        "we",
        "what",
        "which",
        "you",
        "your",
    }
)
_GENERAL_LOCATION_QUERY = re.compile(
    r"\b(?:your address|you(?: guys)? located|where are you(?: guys)?|"
    r"where is (?:your|the|this) company)\b",
    re.IGNORECASE,
)
_GENERAL_CONTACT_QUERY = re.compile(
    r"\b(?:your contact(?: info(?:rmation)?| details)?|"
    r"contact (?:info|information|details)|"
    r"how (?:can|do) i (?:contact|reach) (?:you|your company)|"
    r"ways to (?:contact|reach) you)\b",
    re.IGNORECASE,
)


def is_general_contact_question(question: str) -> bool:
    return bool(_GENERAL_CONTACT_QUERY.search(question))


def is_general_service_question(question: str) -> bool:
    return bool(
        _SERVICE_OVERVIEW_QUERY.search(question)
        and _BROAD_SERVICE_INTENT.search(question)
        and all(
            word in _GENERAL_SERVICE_WORDS for word in re.findall(r"[a-z0-9]+", question.lower())
        )
    )


def is_features_question(question: str) -> bool:
    return bool(_FEATURES_QUERY.search(question))


def is_pricing_question(question: str) -> bool:
    return bool(_PRICING_QUERY.search(question))


def is_generic_pricing_question(question: str) -> bool:
    if not is_pricing_question(question):
        return False
    words = re.findall(r"[a-z0-9]+", question.lower())
    return bool(words) and all(word in _GENERAL_PRICING_WORDS for word in words)


class RetrievalError(Exception):
    """Raised when a retrieval request cannot be answered as asked."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    source_url: str | None
    section_heading: str | None
    chunk_index: int
    content: str
    distance: float
    similarity: float


def _validated_question(question: str, settings: Settings) -> str:
    cleaned = " ".join(question.split())
    if not cleaned:
        raise RetrievalError("A question cannot be empty.")
    if len(cleaned) > settings.retrieval_max_question_length:
        raise RetrievalError(
            "The question is too long: "
            f"{len(cleaned)} characters, limit is {settings.retrieval_max_question_length}."
        )
    return cleaned


def _validated_limit(limit: int | None, settings: Settings) -> int:
    value = settings.retrieval_result_count if limit is None else limit
    if value < 1:
        raise RetrievalError("The result limit must be at least 1.")
    return min(value, MAX_RESULT_CEILING)


def _validated_threshold(threshold: float | None, settings: Settings) -> float:
    value = settings.retrieval_relevance_threshold if threshold is None else threshold
    if not 0.0 <= value <= 1.0:
        raise RetrievalError("The relevance threshold must be between 0 and 1.")
    return value


def _embedding_query(question: str) -> str:
    """Focus broad visitor questions on the kind of source that can answer them."""
    if is_general_service_question(question):
        return "What services does this company offer?"
    if is_generic_pricing_question(question):
        return "What plans, prices, subscriptions, and included items are available?"
    if _GENERAL_LOCATION_QUERY.search(question):
        return "What is the company office address and location?"
    if is_general_contact_question(question):
        return "Company contact information email phone number office address"
    return question


async def retrieve(
    session: AsyncSession,
    *,
    knowledge_base_id: uuid.UUID,
    question: str,
    limit: int | None = None,
    relevance_threshold: float | None = None,
    http_client: httpx.AsyncClient | None = None,
    settings: Settings | None = None,
) -> list[RetrievedChunk]:
    """Return the closest active chunks for a question, best match first."""
    current = settings or get_settings()
    cleaned = _validated_question(question, current)
    result_limit = _validated_limit(limit, current)
    threshold = _validated_threshold(relevance_threshold, current)

    active_set = await load_active_embedding_set(session)
    vector = await embed_question(
        session,
        _embedding_query(cleaned),
        client=http_client,
        settings=current,
    )
    if len(vector) != active_set.dimension:
        raise RetrievalError(
            "The question vector does not match the active embedding set dimension.",
            502,
        )

    statement = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            DocumentChunk.content,
            DocumentChunk.chunk_index,
            DocumentChunk.section_heading,
            Document.title,
            Document.source_url,
            func.VECTOR_TO_STRING(ChunkEmbedding.embedding).label("embedding"),
        )
        .select_from(ChunkEmbedding)
        .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            ChunkEmbedding.knowledge_base_id == knowledge_base_id,
            DocumentChunk.knowledge_base_id == knowledge_base_id,
            ChunkEmbedding.embedding_set_id == active_set.id,
            ChunkEmbedding.is_active.is_(True),
            DocumentChunk.is_active.is_(True),
            Document.status == "ready",
        )
    )
    rows = (await session.execute(statement)).all()
    query_norm = math.sqrt(math.fsum(value * value for value in vector))
    max_distance = 1.0 - threshold
    scored: list[tuple[float, RetrievedChunk]] = []
    for row in rows:
        embedding = parse_vector(row.embedding)
        if len(embedding) != len(vector):
            raise RetrievalError(
                "The stored embedding does not match the active embedding set dimension.",
                500,
            )
        candidate_norm = math.sqrt(math.fsum(value * value for value in embedding))
        if query_norm == 0.0 or candidate_norm == 0.0:
            distance = 1.0
        else:
            similarity = math.fsum(
                left * right for left, right in zip(vector, embedding, strict=True)
            ) / (query_norm * candidate_norm)
            distance = 1.0 - max(-1.0, min(1.0, similarity))
        if distance > max_distance:
            continue
        scored.append(
            (
                distance,
                RetrievedChunk(
                    chunk_id=row.id,
                    document_id=row.document_id,
                    document_title=row.title,
                    source_url=row.source_url,
                    section_heading=row.section_heading,
                    chunk_index=row.chunk_index,
                    content=row.content,
                    distance=distance,
                    similarity=1.0 - distance,
                ),
            )
        )
    scored.sort(
        key=lambda item: (
            item[0],
            item[1].document_id,
            item[1].chunk_index,
            item[1].chunk_id,
        )
    )
    budget = current.retrieval_max_context_characters
    results: list[RetrievedChunk] = []
    used = 0
    for _, chunk in scored:
        if len(results) >= result_limit:
            break
        if used + len(chunk.content) > budget:
            continue
        used += len(chunk.content)
        results.append(chunk)
    return results
