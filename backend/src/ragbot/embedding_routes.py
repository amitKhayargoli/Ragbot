from typing import Annotated, Literal, cast

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

from ragbot.embeddings import EmbeddingError, EmbeddingInput, JinaEmbeddingService

router = APIRouter(prefix="/api/v1/embeddings", tags=["embeddings"])

TextInput = Annotated[str, Field(min_length=1, max_length=131_072)]


class PdfInput(BaseModel):
    pdf: HttpUrl


class EmbeddingRequest(BaseModel):
    input: Annotated[list[TextInput | PdfInput], Field(min_length=1, max_length=64)]
    task: Literal["retrieval.passage", "retrieval.query"]

    @field_validator("input")
    @classmethod
    def validate_texts(cls, values: list[str | PdfInput]) -> list[str | PdfInput]:
        if any(isinstance(value, str) and not value.strip() for value in values):
            raise ValueError("Text inputs cannot be empty.")
        return values

    @model_validator(mode="after")
    def validate_pdf_batch(self) -> "EmbeddingRequest":
        pdf_count = sum(isinstance(value, PdfInput) for value in self.input)
        if pdf_count and (pdf_count != 1 or len(self.input) != 1):
            raise ValueError("PDFs must be embedded one per request.")
        return self


class EmbeddingResponse(BaseModel):
    model: str
    dimensions: int
    embeddings: list[list[float]]
    total_tokens: int | None


def _service(request: Request) -> JinaEmbeddingService:
    return cast(JinaEmbeddingService, request.app.state.embedding_service)


@router.post("", response_model=EmbeddingResponse)
async def create_embeddings(payload: EmbeddingRequest, request: Request) -> EmbeddingResponse:
    inputs: list[EmbeddingInput] = [
        {"pdf": str(value.pdf)} if isinstance(value, PdfInput) else value for value in payload.input
    ]
    try:
        result = await _service(request).embed(inputs, task=payload.task)
    except EmbeddingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return EmbeddingResponse(
        model=result.model,
        dimensions=result.dimensions,
        embeddings=result.embeddings,
        total_tokens=result.total_tokens,
    )
