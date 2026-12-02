import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    content: str
    token_count: int
    section_heading: str | None


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)


def chunk_markdown(
    markdown: str,
    *,
    target_tokens: int = 600,
    max_tokens: int = 800,
    overlap_tokens: int = 80,
) -> list[TextChunk]:
    lines = markdown.splitlines()
    sections: list[tuple[str | None, str]] = []
    heading: str | None = None
    body: list[str] = []
    for line in lines:
        match = re.match(r"^#{1,6}\s+(.+)$", line.strip())
        if match:
            if body:
                sections.append((heading, "\n".join(body).strip()))
                body = []
            heading = match.group(1).strip()
        elif line.strip():
            body.append(line.strip())
    if body:
        sections.append((heading, "\n".join(body).strip()))
    if not sections and markdown.strip():
        sections.append((None, markdown.strip()))

    chunks: list[TextChunk] = []
    for section_heading, content in sections:
        tokens = _tokens(content)
        start = 0
        while start < len(tokens):
            end = min(start + target_tokens, len(tokens))
            if end - start > max_tokens:
                end = start + max_tokens
            chunk_tokens = tokens[start:end]
            chunk = " ".join(chunk_tokens).strip()
            if chunk:
                chunks.append(TextChunk(chunk, len(chunk_tokens), section_heading))
            if end >= len(tokens):
                break
            start = max(start + 1, end - overlap_tokens)
    return chunks
