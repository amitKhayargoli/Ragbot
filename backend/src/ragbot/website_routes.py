from typing import Annotated, cast

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ragbot.website_ingestion import WebsiteIngestionError, WebsiteIngestionService

router = APIRouter(prefix="/api/v1/websites", tags=["websites"])


class DiscoveryRequest(BaseModel):
    url: str
    page_limit: Annotated[int, Field(ge=1, le=100)] = 100
    include_paths: str = ""
    exclude_paths: str = ""


class PageResponse(BaseModel):
    title: str
    url: str


class DiscoveryResponse(BaseModel):
    pages: list[PageResponse]


class ExtractionRequest(BaseModel):
    url: str


class ExtractionResponse(BaseModel):
    markdown: str


def _service(request: Request) -> WebsiteIngestionService:
    return cast(WebsiteIngestionService, request.app.state.website_ingestion)


@router.post("/discover", response_model=DiscoveryResponse)
async def discover(payload: DiscoveryRequest, request: Request) -> DiscoveryResponse:
    try:
        pages = await _service(request).discover(
            payload.url,
            page_limit=payload.page_limit,
            include_paths=payload.include_paths,
            exclude_paths=payload.exclude_paths,
        )
    except WebsiteIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return DiscoveryResponse(pages=[PageResponse(title=page.title, url=page.url) for page in pages])


@router.post("/extract", response_model=ExtractionResponse)
async def extract(payload: ExtractionRequest, request: Request) -> ExtractionResponse:
    try:
        markdown = await _service(request).extract_markdown(payload.url)
    except WebsiteIngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return ExtractionResponse(markdown=markdown)
