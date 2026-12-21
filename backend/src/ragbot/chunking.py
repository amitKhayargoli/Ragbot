import re
from dataclasses import dataclass

_LINK = re.compile(r"\[[^\]]*\]\([^)]+\)")
_LINK_ONLY_LIST_ITEM = re.compile(r"^\s*(?:[*+-]|\d+[.)])\s+\[[^\]]+\]\([^)]+\)\s*$")
_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
_PAGE_MARKER = re.compile(r"^<!--\s*page:\s*(\d+)\s*-->$")
_TOKEN = re.compile(r"\w+|[^\w\s]", flags=re.UNICODE)
_SENTENCE_DELIMITER = re.compile(r"[.!?\u2026]+[\"')\]]*\s+")
_ABBREVIATIONS = {
    "approx",
    "co",
    "dept",
    "dr",
    "e.g",
    "eg",
    "est",
    "etc",
    "fig",
    "i.e",
    "ie",
    "inc",
    "jr",
    "ltd",
    "mr",
    "mrs",
    "ms",
    "no",
    "prof",
    "sr",
    "st",
    "u.s",
    "vs",
    "vol",
}


def remove_navigation_link_lists(markdown: str, *, minimum_links: int = 4) -> str:
    """Remove runs of bare linked list items that are usually website navigation.

    Jina Reader includes site menus and repeated service menus in page content.
    These lines describe destinations, not the products or services on those
    pages, so they should not become standalone retrieval chunks.
    """
    lines = markdown.splitlines()
    cleaned: list[str] = []
    pending: list[str] = []
    link_count = 0

    def flush() -> None:
        nonlocal link_count
        if link_count < minimum_links:
            cleaned.extend(pending)
        pending.clear()
        link_count = 0

    for line in lines:
        stripped = line.strip()
        links = _LINK.findall(line)
        footer_heading = _LINK.sub("", line).strip()
        if len(links) >= minimum_links and footer_heading in {"Solution & Services", "Links"}:
            flush()
            continue
        link_only_line = bool(_LINK_ONLY_LIST_ITEM.fullmatch(line))
        inline_link_only_line = len(links) >= minimum_links and not footer_heading.strip(" \t|•·-*")

        if link_only_line or inline_link_only_line:
            pending.append(line)
            link_count += len(links)
            continue

        if not stripped and pending:
            pending.append(line)
            continue

        flush()
        cleaned.append(line)

    flush()
    return "\n".join(cleaned)


@dataclass(frozen=True)
class TextChunk:
    content: str
    token_count: int
    section_heading: str | None
    page_start: int | None = None
    page_end: int | None = None


@dataclass(frozen=True)
class TextSection:
    text: str
    heading: str | None = None
    page: int | None = None


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    tokens: int


def token_count(text: str) -> int:
    return len(_TOKEN.findall(text))


def _split_markdown_sections(markdown: str) -> list[TextSection]:
    sections: list[TextSection] = []
    heading: str | None = None
    body: list[str] = []
    for line in markdown.splitlines(keepends=True):
        match = _HEADING.match(line.strip())
        if match:
            text = "".join(body).strip()
            if text:
                sections.append(TextSection(text=text, heading=heading))
            heading = match.group(1).strip()
            body = []
        else:
            body.append(line)
    text = "".join(body).strip()
    if text:
        sections.append(TextSection(text=text, heading=heading))
    return sections


def _split_page_sections(markdown: str) -> list[TextSection] | None:
    found = False
    sections: list[TextSection] = []
    page: int | None = None
    body: list[str] = []
    for line in markdown.splitlines(keepends=True):
        match = _PAGE_MARKER.match(line.strip())
        if match:
            found = True
            text = "".join(body).strip()
            if text:
                sections.append(TextSection(text=text, page=page))
            page = int(match.group(1))
            body = []
        else:
            body.append(line)
    if not found:
        return None
    text = "".join(body).strip()
    if text:
        sections.append(TextSection(text=text, page=page))
    return sections


def _trim_span(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    position = 0
    start: int | None = None
    end = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            if start is not None:
                spans.append((start, end))
                start = None
        else:
            line_start = position + len(line) - len(line.lstrip())
            line_end = position + len(line.rstrip())
            if start is None:
                start = line_start
            end = line_end
        position += len(line)
    if start is not None:
        spans.append((start, end))
    return spans


def _looks_like_non_boundary(text: str, punctuation_start: int) -> bool:
    cursor = punctuation_start
    while cursor > 0 and not text[cursor - 1].isspace():
        cursor -= 1
    word = text[cursor:punctuation_start].strip(" \t\n.!?\u2026\"'()[]").lower()
    if word in _ABBREVIATIONS:
        return True
    if len(word) == 1 and word.isalpha():
        return True
    return False


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _SENTENCE_DELIMITER.finditer(text):
        if _looks_like_non_boundary(text, match.start()):
            continue
        span = _trim_span(text, start, match.end())
        if span[1] > span[0]:
            spans.append(span)
        start = match.end()
    if start < len(text):
        span = _trim_span(text, start, len(text))
        if span[1] > span[0]:
            spans.append(span)
    if not spans:
        span = _trim_span(text, 0, len(text))
        if span[1] > span[0]:
            spans.append(span)
    return spans


def _hard_split_spans(
    text: str,
    start: int,
    end: int,
    *,
    max_tokens: int,
    overlap_tokens: int,
) -> list[tuple[int, int]]:
    matches = list(_TOKEN.finditer(text, start, end))
    if not matches:
        return []
    spans: list[tuple[int, int]] = []
    total = len(matches)
    offset = 0
    while offset < total:
        end_token = min(offset + max_tokens, total)
        spans.append((matches[offset].start(), matches[end_token - 1].end()))
        if end_token >= total:
            break
        offset = max(offset + 1, end_token - overlap_tokens)
    return spans


def _merge_tail(
    text: str, spans: list[tuple[int, int]], *, max_tokens: int, min_tokens: int
) -> list[tuple[int, int]]:
    if len(spans) < 2:
        return spans
    last_start, last_end = spans[-1]
    if token_count(text[last_start:last_end]) >= min_tokens:
        return spans
    previous_start, _ = spans[-2]
    if token_count(text[previous_start:last_end]) <= max_tokens:
        return [*spans[:-2], (previous_start, last_end)]
    return spans


def _chunk_section(
    section: TextSection,
    *,
    target_tokens: int,
    max_tokens: int,
    overlap_tokens: int,
    min_tokens: int,
) -> list[TextChunk]:
    text = section.text
    if not text.strip():
        return []
    units: list[_Unit] = []
    for paragraph_start, paragraph_end in _paragraph_spans(text):
        paragraph = text[paragraph_start:paragraph_end]
        paragraph_tokens = token_count(paragraph)
        if paragraph_tokens <= max_tokens:
            if paragraph_tokens:
                units.append(_Unit(paragraph_start, paragraph_end, paragraph_tokens))
            continue
        for sentence_start, sentence_end in _sentence_spans(paragraph):
            start = paragraph_start + sentence_start
            end = paragraph_start + sentence_end
            tokens = token_count(text[start:end])
            if tokens:
                units.append(_Unit(start, end, tokens))

    def span_tokens(items: list[_Unit]) -> int:
        return token_count(text[items[0].start : items[-1].end])

    spans: list[tuple[int, int]] = []
    current: list[_Unit] = []
    index = 0
    while index < len(units):
        unit = units[index]
        if unit.tokens > max_tokens:
            if current:
                spans.append((current[0].start, current[-1].end))
                current = []
            spans.extend(
                _hard_split_spans(
                    text,
                    unit.start,
                    unit.end,
                    max_tokens=max_tokens,
                    overlap_tokens=overlap_tokens,
                )
            )
            index += 1
            continue
        if not current:
            current = [unit]
            index += 1
            continue
        candidate = [*current, unit]
        if span_tokens(candidate) <= target_tokens:
            current = candidate
            index += 1
            continue
        spans.append((current[0].start, current[-1].end))
        overlap: list[_Unit] = []
        budget = overlap_tokens
        for previous in reversed(current[1:]):
            if previous.tokens <= budget:
                overlap.insert(0, previous)
                budget -= previous.tokens
            else:
                break
        next_units = [*overlap, unit]
        while len(next_units) > 1 and span_tokens(next_units) > max_tokens:
            next_units.pop(0)
        current = next_units
        index += 1
    if current:
        spans.append((current[0].start, current[-1].end))

    spans = _merge_tail(text, spans, max_tokens=max_tokens, min_tokens=min_tokens)
    chunks: list[TextChunk] = []
    for start, end in spans:
        content = text[start:end].strip()
        tokens = token_count(content)
        if not content or not tokens:
            continue
        chunks.append(
            TextChunk(
                content=content,
                token_count=tokens,
                section_heading=section.heading,
                page_start=section.page,
                page_end=section.page,
            )
        )
    return chunks


def chunk_document(
    markdown: str,
    *,
    target_tokens: int = 600,
    max_tokens: int = 800,
    overlap_tokens: int = 80,
    min_tokens: int = 100,
) -> list[TextChunk]:
    if max_tokens <= 0 or target_tokens <= 0:
        raise ValueError("Token limits must be positive.")
    if overlap_tokens < 0:
        raise ValueError("Overlap must not be negative.")
    target_tokens = min(target_tokens, max_tokens)
    sections = _split_page_sections(markdown)
    if sections is None:
        sections = _split_markdown_sections(markdown)
        if not sections and markdown.strip():
            sections = [TextSection(text=markdown.strip())]
    chunks: list[TextChunk] = []
    for section in sections:
        chunks.extend(
            _chunk_section(
                section,
                target_tokens=target_tokens,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
                min_tokens=min_tokens,
            )
        )
    return chunks


def chunk_markdown(
    markdown: str,
    *,
    target_tokens: int = 600,
    max_tokens: int = 800,
    overlap_tokens: int = 80,
    min_tokens: int = 100,
) -> list[TextChunk]:
    return chunk_document(
        markdown,
        target_tokens=target_tokens,
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
        min_tokens=min_tokens,
    )
