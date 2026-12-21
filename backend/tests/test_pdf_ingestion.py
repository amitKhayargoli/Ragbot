from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from ragbot.pdf_ingestion import PdfIngestionError, extract_pdf


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[list[str]]) -> bytes:
    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{4 + index * 2} 0 R" for index in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for index, lines in enumerate(pages):
        content_number = 5 + index * 2
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_number} 0 R >>"
            ).encode()
        )
        instructions = ["BT", "/F1 12 Tf", "72 720 Td"]
        for line_index, line in enumerate(lines):
            if line_index:
                instructions.append("0 -16 Td")
            instructions.append(f"({_escape(line)}) Tj")
        instructions.append("ET")
        stream = "\n".join(instructions).encode("latin-1")
        objects.append(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )
    payload = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload.extend(f"{number} 0 obj\n".encode())
        payload.extend(body)
        payload.extend(b"\nendobj\n")
    xref_offset = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        payload.extend(f"{offset:010d} 00000 n \n".encode())
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    )
    payload.extend(trailer.encode())
    return bytes(payload)


def test_extracts_clean_text_per_page_and_keeps_page_numbers() -> None:
    data = make_pdf(
        [
            [
                "Ragbot keeps every answer grounded in your uploaded sources.",
                "Second line of the first page adds more words.",
            ],
            [
                "Page two explains how PDF ingestion and extraction works today.",
                "This sentence also keeps the page above the empty threshold.",
            ],
        ]
    )
    extraction = extract_pdf(data)

    assert extraction.page_count == 2
    assert [page.number for page in extraction.pages] == [1, 2]
    assert "Ragbot keeps every answer grounded" in extraction.pages[0].text
    assert "Second line of the first page adds more words." in extraction.pages[0].text
    markdown = extraction.to_markdown()
    assert "<!-- page: 1 -->" in markdown
    assert "<!-- page: 2 -->" in markdown
    assert extraction.warning() is None


def test_removes_repeated_headers_and_footers() -> None:
    bodies = [
        "First page describes the support policy in enough detail to be useful.",
        "Second page explains escalation steps for urgent customer requests.",
        "Third page covers billing questions and common account changes.",
    ]
    data = make_pdf(
        [
            ["Acme Support Handbook", bodies[0], "Page 1 of 3"],
            ["Acme Support Handbook", bodies[1], "Page 2 of 3"],
            ["Acme Support Handbook", bodies[2], "Page 3 of 3"],
        ]
    )
    extraction = extract_pdf(data)

    assert [page.number for page in extraction.pages] == [1, 2, 3]
    for page, body in zip(extraction.pages, bodies, strict=True):
        assert "Acme Support Handbook" not in page.text
        assert "Page " not in page.text
        assert body in page.text


def test_scanned_or_empty_pdf_is_rejected_with_a_clear_error() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = BytesIO()
    writer.write(buffer)

    with pytest.raises(PdfIngestionError, match="Scanned"):
        extract_pdf(buffer.getvalue())


def test_password_protected_pdf_is_rejected_with_a_clear_error() -> None:
    reader = PdfReader(BytesIO(make_pdf([["Protected text that should not be readable."]])))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.encrypt("secret")
    buffer = BytesIO()
    writer.write(buffer)

    with pytest.raises(PdfIngestionError, match="password-protected"):
        extract_pdf(buffer.getvalue())


def test_corrupt_and_non_pdf_files_are_rejected() -> None:
    with pytest.raises(PdfIngestionError, match="Only PDF files"):
        extract_pdf(b"not a pdf")
    with pytest.raises(PdfIngestionError, match="could not be read"):
        extract_pdf(b"%PDF-1.4 broken content")


def test_partial_empty_pages_are_reported_in_a_warning() -> None:
    data = make_pdf(
        [
            ["A full page of text with plenty of characters to be indexed."],
            [""],
            ["Another full page of text with plenty of characters to index."],
        ]
    )
    extraction = extract_pdf(data)

    assert [page.number for page in extraction.pages] == [1, 3]
    assert extraction.empty_pages == [2]
    assert extraction.warning() == "Pages 2 had no extractable text (scanned images)."
