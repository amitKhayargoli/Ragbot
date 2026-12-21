"""Embeddings served by the locally installed Ollama instance."""

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx

DEFAULT_BATCH_SIZE = 16
MAX_ATTEMPTS = 3


class EmbeddingError(Exception):
    """Raised when embeddings cannot be produced with the configured model."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class EmbeddingResult:
    model: str
    dimensions: int
    embeddings: list[list[float]]
    total_tokens: int | None = None


class OllamaEmbeddingClient:
    """Thin client for Ollama's ``POST /api/embed`` endpoint.

    Documents and visitor questions must go through the same model and
    dimension, which is why both entry points live on one client.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        model: str,
        dimensions: int,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> None:
        if dimensions <= 0:
            raise EmbeddingError("Embedding dimension must be positive.", 500)
        if batch_size <= 0:
            raise EmbeddingError("Embedding batch size must be positive.", 500)
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._dimensions = dimensions
        self._batch_size = batch_size

    @property
    def endpoint(self) -> str:
        return f"{self._base_url}/api/embed"

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def batch_size(self) -> int:
        return self._batch_size

    async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        """Embed document chunks in batches, preserving input order."""
        if not texts:
            raise EmbeddingError("No text was supplied for embedding.")
        vectors: list[list[float]] = []
        total_tokens = 0
        tokens_known = False
        model = self._model
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            result = await self._embed_batch(batch)
            vectors.extend(result.embeddings)
            model = result.model
            if result.total_tokens is not None:
                total_tokens += result.total_tokens
                tokens_known = True
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"Ollama returned {len(vectors)} vectors for {len(texts)} inputs.", 502
            )
        return EmbeddingResult(
            model=model,
            dimensions=self._dimensions,
            embeddings=vectors,
            total_tokens=total_tokens if tokens_known else None,
        )

    async def embed_query(self, text: str) -> list[float]:
        """Embed one visitor question with the same model as the documents."""
        if not text.strip():
            raise EmbeddingError("A question cannot be empty.")
        result = await self._embed_batch([text])
        return result.embeddings[0]

    async def _embed_batch(self, texts: list[str]) -> EmbeddingResult:
        for index, text in enumerate(texts):
            if not text.strip():
                raise EmbeddingError(f"Input at position {index} is empty.")

        payload = await self._post(
            {"model": self._model, "input": texts, "dimensions": self._dimensions}
        )
        raw_vectors = payload.get("embeddings")
        if not isinstance(raw_vectors, list):
            raise EmbeddingError("Ollama embeddings returned an invalid response.", 502)
        if len(raw_vectors) != len(texts):
            raise EmbeddingError(
                f"Ollama returned {len(raw_vectors)} vectors for {len(texts)} inputs.",
                502,
            )

        vectors: list[list[float]] = []
        for raw_vector in raw_vectors:
            try:
                vector = [float(value) for value in raw_vector]
            except (TypeError, ValueError) as exc:
                raise EmbeddingError("Ollama embeddings returned an invalid vector.", 502) from exc
            if len(vector) != self._dimensions:
                raise EmbeddingError(
                    "Ollama returned vectors with unexpected dimensions: "
                    f"expected {self._dimensions}, got {len(vector)}.",
                    502,
                )
            vectors.append(vector)

        raw_tokens = payload.get("prompt_eval_count")
        total_tokens = int(raw_tokens) if isinstance(raw_tokens, int) else None
        return EmbeddingResult(
            model=str(payload.get("model") or self._model),
            dimensions=self._dimensions,
            embeddings=vectors,
            total_tokens=total_tokens,
        )

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await self._client.post(
                    self.endpoint,
                    headers={"accept": "application/json", "content-type": "application/json"},
                    json=body,
                )
                if response.status_code >= 500 or response.status_code == 429:
                    response.raise_for_status()
                if response.status_code >= 400:
                    raise EmbeddingError(
                        "Ollama rejected the embedding request "
                        f"({response.status_code}): {_detail(response)}",
                        502,
                    )
                response.raise_for_status()
                payload = response.json()
            except EmbeddingError:
                raise
            except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                retryable = isinstance(exc, httpx.TransportError) or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and (exc.response.status_code == 429 or exc.response.status_code >= 500)
                )
                if not retryable or attempt == MAX_ATTEMPTS - 1:
                    break
                await asyncio.sleep(0.25 * (2**attempt))
                continue
            if not isinstance(payload, dict):
                raise EmbeddingError("Ollama embeddings returned an invalid response.", 502)
            return payload

        if isinstance(last_error, httpx.TransportError):
            raise EmbeddingError(
                f"Ollama embeddings are unreachable at {self._base_url}. "
                "Start Ollama and pull the embedding model.",
                503,
            ) from last_error
        raise EmbeddingError("Ollama embeddings could not process this input.", 502) from last_error


def _detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:200] or "no detail"
    if isinstance(payload, dict) and isinstance(payload.get("error"), str):
        return str(payload["error"])[:200]
    return str(payload)[:200]
