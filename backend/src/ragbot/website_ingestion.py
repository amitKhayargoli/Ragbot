import asyncio
import fnmatch
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx

ResolveHost = Callable[[str], Awaitable[None]]
_NON_HTML_EXTENSIONS = frozenset(
    {
        ".7z",
        ".avi",
        ".bmp",
        ".css",
        ".csv",
        ".doc",
        ".docx",
        ".gif",
        ".ico",
        ".jpeg",
        ".jpg",
        ".js",
        ".json",
        ".m4a",
        ".m4v",
        ".mov",
        ".mp3",
        ".mp4",
        ".mpeg",
        ".pdf",
        ".png",
        ".ppt",
        ".pptx",
        ".rar",
        ".svg",
        ".tar",
        ".wav",
        ".webm",
        ".webp",
        ".woff",
        ".woff2",
        ".xls",
        ".xlsx",
        ".xml",
        ".zip",
    }
)


class WebsiteIngestionError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DiscoveredPage:
    title: str
    url: str


@dataclass(frozen=True)
class ScrapedPage:
    title: str
    url: str
    markdown: str


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self._in_title = True
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)

    @property
    def title(self) -> str:
        return " ".join("".join(self.title_parts).split())


async def resolve_public_host(hostname: str) -> None:
    try:
        records = await asyncio.to_thread(socket.getaddrinfo, hostname, None)
    except socket.gaierror as exc:
        raise WebsiteIngestionError("The website hostname could not be resolved.") from exc
    if not records:
        raise WebsiteIngestionError("The website hostname could not be resolved.")
    for record in records:
        address = ipaddress.ip_address(record[4][0])
        if not address.is_global:
            raise WebsiteIngestionError("Private or local network addresses are not allowed.")


def normalize_public_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise WebsiteIngestionError("Enter a valid public HTTP or HTTPS URL.")
    if parsed.username or parsed.password:
        raise WebsiteIngestionError("URLs containing credentials are not allowed.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise WebsiteIngestionError("The website URL contains an invalid port.") from exc
    host = parsed.hostname.encode("idna").decode("ascii").lower()
    netloc = host
    if ":" in host:
        netloc = f"[{host}]"
    if port and port != (443 if parsed.scheme == "https" else 80):
        netloc = f"{netloc}:{port}"
    path = parsed.path or "/"
    return urlunsplit((parsed.scheme, netloc, path, parsed.query, ""))


def _origin(url: str) -> tuple[str, str, int | None]:
    parsed = urlsplit(url)
    return parsed.scheme, parsed.hostname or "", parsed.port


def _title_from_url(url: str) -> str:
    path = urlsplit(url).path.rstrip("/")
    if not path:
        return "Home"
    slug = path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(?:html?|php|aspx?)$", "", slug, flags=re.IGNORECASE)
    title = re.sub(r"[-_]+", " ", slug).strip()
    return title.title() or "Page"


def _matches_path(url: str, includes: list[str], excludes: list[str]) -> bool:
    path = urlsplit(url).path or "/"
    included = not includes or any(fnmatch.fnmatch(path, pattern) for pattern in includes)
    return included and not any(fnmatch.fnmatch(path, pattern) for pattern in excludes)


def _is_crawlable_document_url(url: str) -> bool:
    path = urlsplit(url).path.lower()
    return not any(path.endswith(extension) for extension in _NON_HTML_EXTENSIONS)


def _patterns(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class WebsiteIngestionService:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        jina_api_key: str | None,
        jina_reader_base_url: str,
        resolver: ResolveHost = resolve_public_host,
    ) -> None:
        self._client = client
        self._jina_api_key = jina_api_key
        self._jina_reader_base_url = jina_reader_base_url.rstrip("/")
        self._resolver = resolver

    async def _validate(self, value: str) -> str:
        url = normalize_public_url(value)
        await self._resolver(urlsplit(url).hostname or "")
        return url

    async def _get(self, value: str, *, accept: str) -> httpx.Response:
        url = await self._validate(value)
        for _ in range(4):
            response = await self._client.get(
                url,
                headers={"accept": accept, "user-agent": "RagbotWebsiteDiscovery/0.1"},
            )
            if response.status_code not in {301, 302, 303, 307, 308}:
                response.raise_for_status()
                return response
            location = response.headers.get("location")
            if not location:
                break
            url = await self._validate(urljoin(url, location))
        raise WebsiteIngestionError("The website redirected too many times.", 502)

    async def discover(
        self,
        value: str,
        *,
        page_limit: int,
        include_paths: str = "",
        exclude_paths: str = "",
    ) -> list[DiscoveredPage]:
        base_url = await self._validate(value)
        base_origin = _origin(base_url)
        includes = _patterns(include_paths)
        excludes = _patterns(exclude_paths)
        found: dict[str, DiscoveredPage] = {}

        def add(candidate: str, title: str = "") -> None:
            try:
                normalized = normalize_public_url(urljoin(base_url, candidate))
            except WebsiteIngestionError:
                return
            if (
                _origin(normalized) != base_origin
                or not _is_crawlable_document_url(normalized)
                or not _matches_path(normalized, includes, excludes)
            ):
                return
            if normalized not in found and len(found) < page_limit:
                found[normalized] = DiscoveredPage(title or _title_from_url(normalized), normalized)

        add(base_url)

        sitemap_urls: list[str] = []
        robots_url = urljoin(base_url, "/robots.txt")
        try:
            robots = await self._get(robots_url, accept="text/plain")
            for line in robots.text.splitlines():
                if line.lower().startswith("sitemap:"):
                    sitemap_urls.append(line.split(":", 1)[1].strip())
        except (httpx.HTTPError, WebsiteIngestionError):
            pass
        if not sitemap_urls:
            sitemap_urls.append(urljoin(base_url, "/sitemap.xml"))

        pending = sitemap_urls[:5]
        visited_sitemaps: set[str] = set()
        while pending and len(found) < page_limit:
            sitemap_url = pending.pop(0)
            if sitemap_url in visited_sitemaps or _origin(sitemap_url) != base_origin:
                continue
            visited_sitemaps.add(sitemap_url)
            try:
                response = await self._get(sitemap_url, accept="application/xml,text/xml")
                root = ElementTree.fromstring(response.text)
            except (httpx.HTTPError, WebsiteIngestionError, ElementTree.ParseError):
                continue
            locations = [
                node.text.strip()
                for node in root.iter()
                if node.tag.rsplit("}", 1)[-1] == "loc" and node.text
            ]
            if root.tag.rsplit("}", 1)[-1] == "sitemapindex":
                pending.extend(locations[: max(0, 20 - len(pending))])
            else:
                for location in locations:
                    add(location)

        try:
            home = await self._get(base_url, accept="text/html")
            parser = _PageParser()
            parser.feed(home.text)
            if base_url in found and parser.title:
                found[base_url] = DiscoveredPage(parser.title, base_url)
            for link in parser.links:
                add(link)
        except (httpx.HTTPError, WebsiteIngestionError):
            if len(found) == 1:
                raise WebsiteIngestionError("The website could not be fetched.", 502) from None

        return list(found.values())

    async def extract_markdown(self, value: str) -> str:
        url = await self._validate(value)
        if not self._jina_api_key:
            raise WebsiteIngestionError("Jina Reader is not configured. Add JINA_API_KEY.", 503)
        try:
            response = await self._client.get(
                f"{self._jina_reader_base_url}/{url}",
                headers={
                    "accept": "text/markdown",
                    "authorization": f"Bearer {self._jina_api_key}",
                    "user-agent": "RagbotWebsiteIngestion/0.1",
                    "x-retain-images": "none",
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise WebsiteIngestionError("Jina Reader could not extract this page.", 502) from exc
        return response.text

    async def crawl_rendered(
        self,
        value: str,
        *,
        page_limit: int,
        include_paths: str = "",
        exclude_paths: str = "",
        max_depth: int = 4,
        max_total_bytes: int = 50 * 1024 * 1024,
        on_page: Callable[[ScrapedPage], Awaitable[None]] | None = None,
        on_page_error: Callable[[str], Awaitable[None]] | None = None,
        extra_urls: list[str] | None = None,
    ) -> list[ScrapedPage]:
        base_url = await self._validate(value)
        base_origin = _origin(base_url)
        includes = _patterns(include_paths)
        excludes = _patterns(exclude_paths)
        try:
            discovered = await self.discover(
                base_url,
                page_limit=page_limit,
                include_paths=include_paths,
                exclude_paths=exclude_paths,
            )
        except WebsiteIngestionError:
            discovered = []
        explicit_urls = [
            normalized
            for normalized in [await self._validate(url) for url in extra_urls or []]
            if _is_crawlable_document_url(normalized)
        ]
        if any(_origin(url) != base_origin for url in explicit_urls):
            raise WebsiteIngestionError("Additional pages must belong to this website.")
        seed_urls = [
            base_url,
            *(url for url in explicit_urls if url != base_url),
            *(page.url for page in discovered if page.url != base_url),
        ]
        pending: list[tuple[str, int]] = [(url, 0) for url in seed_urls]
        seen: set[str] = set()
        pages: list[ScrapedPage] = []
        fetched_count = 0
        total_bytes = 0
        link_pattern = re.compile(r"\[[^\]]*\]\(([^)\s]+)")

        while pending and fetched_count < page_limit:
            current, depth = pending.pop(0)
            normalized = normalize_public_url(current)
            if (
                normalized in seen
                or _origin(normalized) != base_origin
                or not _is_crawlable_document_url(normalized)
            ):
                continue
            seen.add(normalized)
            try:
                markdown = await self.extract_markdown(normalized)
            except WebsiteIngestionError:
                if on_page_error is not None:
                    await on_page_error(normalized)
                continue
            fetched_count += 1
            page_bytes = len(markdown.encode("utf-8"))
            if page_bytes > 2 * 1024 * 1024:
                raise WebsiteIngestionError("A rendered page exceeded the 2 MiB limit.", 413)
            total_bytes += page_bytes
            if total_bytes > max_total_bytes:
                raise WebsiteIngestionError("The crawl exceeded the 50 MiB limit.", 413)
            title_match = re.search(r"(?m)^Title:\s*(.+)$", markdown)
            title = title_match.group(1).strip() if title_match else _title_from_url(normalized)
            if _matches_path(normalized, includes, excludes):
                page = ScrapedPage(title, normalized, markdown)
                pages.append(page)
                if on_page is not None:
                    await on_page(page)
            if depth >= max_depth:
                continue
            for target in link_pattern.findall(markdown):
                try:
                    candidate = normalize_public_url(urljoin(normalized, target.strip("<>")))
                except WebsiteIngestionError:
                    continue
                if (
                    _origin(candidate) == base_origin
                    and _is_crawlable_document_url(candidate)
                    and candidate not in seen
                ):
                    pending.append((candidate, depth + 1))
        return pages
