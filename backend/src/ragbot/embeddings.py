import asyncio
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias

import httpx

EmbeddingTask: TypeAlias = Literal["retrieval.passage", "retrieval.query"]
EmbeddingInput: TypeAlias = str | dict[str, str]


class EmbeddingError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class EmbeddingResult:
    model: str
    dimensions: int
    embeddings: list[list[float]]
    total_tokens: int | None


class JinaEmbeddingService:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        api_key: str | None,
        endpoint: str,
        model: str,
        dimensions: int,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self._endpoint = endpoint
        self._model = model
        self._dimensions = dimensions

    async def embed(
        self,
        inputs: list[EmbeddingInput],
        *,
        task: EmbeddingTask,
    ) -> EmbeddingResult:
        if not self._api_key:
            raise EmbeddingError("Jina Embeddings is not configured. Add JINA_API_KEY.", 503)
        payload: dict[str, Any] | None = None
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = await self._client.post(
                    self._endpoint,
                    headers={
                        "accept": "application/json",
                        "authorization": f"Bearer {self._api_key}",
                        "content-type": "application/json",
                        "user-agent": "RagbotEmbeddingIngestion/0.1",
                    },
                    json={
                        "model": self._model,
                        "task": task,
                        "dimensions": self._dimensions,
                        "normalized": True,
                        "input": inputs,
                    },
                )
                if response.status_code == 429 or response.status_code >= 500:
                    response.raise_for_status()
                response.raise_for_status()
                payload = response.json()
                break
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                retryable = isinstance(exc, httpx.TransportError) or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and (exc.response.status_code == 429 or exc.response.status_code >= 500)
                )
                if not retryable or attempt == 2:
                    break
                await asyncio.sleep(0.25 * (2**attempt))
        if payload is None:
            raise EmbeddingError(
                "Jina Embeddings could not process this input.", 502
            ) from last_error

        try:
            data = sorted(payload["data"], key=lambda item: item["index"])
            vectors = [[float(value) for value in item["embedding"]] for item in data]
            model = str(payload.get("model") or self._model)
            raw_tokens = payload.get("usage", {}).get("total_tokens")
            total_tokens = int(raw_tokens) if raw_tokens is not None else None
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingError("Jina Embeddings returned an invalid response.", 502) from exc

        if len(vectors) != len(inputs) or any(
            len(vector) != self._dimensions for vector in vectors
        ):
            raise EmbeddingError(
                "Jina Embeddings returned vectors with unexpected dimensions.", 502
            )
        return EmbeddingResult(model, self._dimensions, vectors, total_tokens)
