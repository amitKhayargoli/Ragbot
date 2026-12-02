import httpx
import pytest

from ragbot.website_ingestion import WebsiteIngestionError, WebsiteIngestionService


async def allow_host(_: str) -> None:
    return None


@pytest.mark.asyncio
async def test_discovers_sitemap_and_same_origin_html_links() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="Sitemap: https://example.com/site-map.xml")
        if request.url.path == "/site-map.xml":
            return httpx.Response(
                200,
                text="""<?xml version="1.0"?>
                <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                  <url><loc>https://example.com/docs/start</loc></url>
                  <url><loc>https://other.example/ignored</loc></url>
                </urlset>""",
            )
        if request.url.path == "/":
            return httpx.Response(
                200,
                text='<html><title>Example Help</title><a href="/about">About</a></html>',
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key=None,
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        pages = await service.discover("https://example.com", page_limit=10)

    assert [(page.title, page.url) for page in pages] == [
        ("Example Help", "https://example.com/"),
        ("Start", "https://example.com/docs/start"),
        ("About", "https://example.com/about"),
    ]


@pytest.mark.asyncio
async def test_discovery_applies_include_and_exclude_paths() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/sitemap.xml":
            return httpx.Response(
                200,
                text="""<urlset>
                  <url><loc>https://example.com/docs/start</loc></url>
                  <url><loc>https://example.com/docs/private/secret</loc></url>
                  <url><loc>https://example.com/pricing</loc></url>
                </urlset>""",
            )
        return httpx.Response(200, text="<html></html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key=None,
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        pages = await service.discover(
            "https://example.com",
            page_limit=10,
            include_paths="/docs/*",
            exclude_paths="/docs/private/*",
        )

    assert [page.url for page in pages] == ["https://example.com/docs/start"]


@pytest.mark.asyncio
async def test_jina_extraction_requires_api_key() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(500))
    async with httpx.AsyncClient(transport=transport) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key=None,
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        with pytest.raises(WebsiteIngestionError, match="JINA_API_KEY") as error:
            await service.extract_markdown("https://example.com/page")
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_jina_extraction_sends_key_and_returns_markdown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://r.jina.ai/https://example.com/page"
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.headers["x-retain-images"] == "none"
        return httpx.Response(200, text="# Extracted page")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        markdown = await service.extract_markdown("https://example.com/page")

    assert markdown == "# Extracted page"


@pytest.mark.asyncio
async def test_rendered_crawl_recursively_discovers_same_origin_links() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "r.jina.ai":
            return httpx.Response(404)
        assert request.headers["x-retain-images"] == "none"
        if str(request.url).endswith("https://example.com/"):
            return httpx.Response(
                200,
                text=(
                    "Title: Home\n# Home\n"
                    "[About](https://example.com/about) "
                    "[External](https://other.example/page)"
                ),
            )
        if str(request.url).endswith("https://example.com/about"):
            return httpx.Response(200, text="Title: About us\n# About")
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        pages = await service.crawl_rendered("https://example.com", page_limit=10)

    assert [(page.title, page.url) for page in pages] == [
        ("Home", "https://example.com/"),
        ("About us", "https://example.com/about"),
    ]


@pytest.mark.asyncio
async def test_rendered_crawl_enforces_total_output_limit() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text="# Page\ncontent"))
    async with httpx.AsyncClient(transport=transport) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        with pytest.raises(WebsiteIngestionError, match="50 MiB"):
            await service.crawl_rendered(
                "https://example.com",
                page_limit=10,
                max_total_bytes=4,
            )
