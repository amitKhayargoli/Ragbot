import re
import unicodedata
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader


class PdfIngestionError(ValueError):
    """Raised when a PDF cannot be turned into usable text."""


@dataclass(frozen=True)
class ExtractedPage:
    number: int
    text: str


@dataclass(frozen=True)
class PdfExtraction:
    pages: list[ExtractedPage]
    page_count: int
    empty_pages: list[int]

    def to_markdown(self) -> str:
        return "\n\n".join(f"<!-- page: {page.number} -->\n{page.text}" for page in self.pages)

    def warning(self) -> str | None:
        if not self.empty_pages:
            return None
        listed = ", ".join(str(number) for number in self.empty_pages[:20])
        suffix = ", ..." if len(self.empty_pages) > 20 else ""
        return f"Pages {listed}{suffix} had no extractable text (scanned images)."


def _normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    joined: list[str] = []
    for line in lines:
        if joined and joined[-1].endswith("-") and line and line[0].islower():
            joined[-1] = joined[-1][:-1] + line
        else:
            joined.append(line)
    cleaned: list[str] = []
    for line in joined:
        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
        else:
            cleaned.append(line)
    return "\n".join(cleaned).strip()


def _line_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _boundary_indexes(lines: list[str]) -> list[int]:
    non_empty = [index for index, line in enumerate(lines) if line.strip()]
    return non_empty[:2] + non_empty[-2:]


def _repeated_boundary_lines(pages: list[str], page_count: int, ratio: float) -> set[str]:
    if page_count < 3:
        return set()
    counts: dict[str, int] = {}
    for page in pages:
        lines = page.split("\n")
        keys = {
            _line_key(lines[index])
            for index in _boundary_indexes(lines)
            if 3 <= len(lines[index].strip()) <= 120
        }
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    threshold = max(2, int(page_count * ratio))
    return {key for key, count in counts.items() if count >= threshold}


def _strip_boundary_lines(text: str, repeated: set[str]) -> str:
    if not repeated:
        return text
    lines = text.split("\n")
    boundary = set(_boundary_indexes(lines))
    kept = [
        line
        for index, line in enumerate(lines)
        if not (index in boundary and _line_key(line) in repeated)
    ]
    return "\n".join(kept).strip()


def extract_pdf(
    data: bytes,
    *,
    max_pages: int = 500,
    min_page_chars: int = 40,
    repeated_line_ratio: float = 0.3,
) -> PdfExtraction:
    if not data.startswith(b"%PDF-"):
        raise PdfIngestionError("Only PDF files are supported.")
    try:
        reader = PdfReader(BytesIO(data))
    except Exception as exc:
        raise PdfIngestionError("The PDF could not be read.") from exc
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception as exc:
            raise PdfIngestionError("This PDF is password-protected.") from exc
        if not unlocked:
            raise PdfIngestionError("This PDF is password-protected.")
    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise PdfIngestionError("The PDF could not be read.") from exc
    if page_count == 0:
        raise PdfIngestionError("The PDF has no pages.")
    if page_count > max_pages:
        raise PdfIngestionError(f"The PDF has {page_count} pages; the limit is {max_pages}.")
    raw_pages: list[str] = []
    failed_pages = 0
    for page in reader.pages:
        try:
            raw_pages.append(page.extract_text() or "")
        except Exception:
            raw_pages.append("")
            failed_pages += 1
    if failed_pages == page_count:
        raise PdfIngestionError("The PDF text could not be extracted.")
    normalized = [_normalize_text(raw) for raw in raw_pages]
    repeated = _repeated_boundary_lines(normalized, page_count, repeated_line_ratio)
    pages: list[ExtractedPage] = []
    empty_pages: list[int] = []
    for index, text in enumerate(normalized):
        cleaned = _strip_boundary_lines(text, repeated)
        number = index + 1
        if len(re.sub(r"\s+", "", cleaned)) < min_page_chars:
            empty_pages.append(number)
            continue
        pages.append(ExtractedPage(number, cleaned))
    if not pages:
        raise PdfIngestionError("No extractable text found. Scanned PDFs are not supported yet.")
    return PdfExtraction(pages, page_count, empty_pages)
