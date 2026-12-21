import asyncio

import httpx
import pytest

from ragbot.website_ingestion import ScrapedPage, WebsiteIngestionError, WebsiteIngestionService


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
                    "[Video](https://example.com/videos/demo.mp4) "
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
async def test_rendered_crawl_includes_explicit_unlinked_page() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "r.jina.ai":
            if str(request.url).endswith("https://example.com/stb"):
                return httpx.Response(200, text="Title: STB\n# Set-top box")
            return httpx.Response(200, text="Title: Login\n# Login")
        if request.url.path == "/":
            return httpx.Response(200, text="<html><title>Login</title></html>")
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        pages = await service.crawl_rendered(
            "https://example.com",
            page_limit=10,
            extra_urls=["https://example.com/stb"],
        )

    assert [(page.title, page.url) for page in pages] == [
        ("Login", "https://example.com/"),
        ("STB", "https://example.com/stb"),
    ]


@pytest.mark.asyncio
async def test_rendered_crawl_reports_pages_before_the_crawl_finishes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("https://example.com/"):
            return httpx.Response(
                200,
                text="Title: Home\n[About](https://example.com/about)",
            )
        if str(request.url).endswith("https://example.com/about"):
            return httpx.Response(200, text="Title: About us\n# About")
        return httpx.Response(404)

    second_started = asyncio.Event()
    release_second = asyncio.Event()
    observed: list[str] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        extract = service.extract_markdown

        async def slow_extract(url: str) -> str:
            if url.endswith("/about"):
                second_started.set()
                await release_second.wait()
            return await extract(url)

        service.extract_markdown = slow_extract

        async def on_page(page: ScrapedPage) -> None:
            observed.append(page.url)

        task = asyncio.create_task(
            service.crawl_rendered("https://example.com", page_limit=10, on_page=on_page)
        )
        await asyncio.wait_for(second_started.wait(), timeout=2)
        assert observed == ["https://example.com/"]
        assert not task.done()
        release_second.set()
        await task

    assert observed == ["https://example.com/", "https://example.com/about"]


@pytest.mark.asyncio
async def test_rendered_crawl_keeps_pages_when_one_extraction_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("https://example.com/"):
            return httpx.Response(
                200,
                text=(
                    "Title: Home\n"
                    "[Good](https://example.com/good) "
                    "[Broken](https://example.com/broken)"
                ),
            )
        if str(request.url).endswith("https://example.com/good"):
            return httpx.Response(200, text="Title: Good\n# Good")
        return httpx.Response(502)

    failures: list[str] = []

    async def on_page_error(url: str) -> None:
        failures.append(url)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = WebsiteIngestionService(
            client,
            jina_api_key="test-key",
            jina_reader_base_url="https://r.jina.ai",
            resolver=allow_host,
        )
        pages = await service.crawl_rendered(
            "https://example.com",
            page_limit=10,
            on_page_error=on_page_error,
        )

    assert [page.url for page in pages] == [
        "https://example.com/",
        "https://example.com/good",
    ]
    assert failures == ["https://example.com/broken"]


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
