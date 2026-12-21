import uuid

from ragbot.public_chat_routes import _contact_context, _service_context
from ragbot.retrieval import RetrievedChunk


def chunk(title: str, url: str, content: str = "") -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title=title,
        source_url=url,
        section_heading=None,
        chunk_index=0,
        content=content,
        distance=0.2,
        similarity=0.8,
    )


def test_contact_context_excludes_unrelated_services() -> None:
    services = chunk("Services", "https://example.com/services")
    contact = chunk(
        "Contact Form",
        "https://example.com/contact-us",
        "Email info@example.com Phone 123 License and Qualification: recruitment agency",
    )

    assert [item.content for item in _contact_context([services, contact])] == [
        "Email info@example.com Phone 123"
    ]


def test_contact_context_preserves_results_without_a_contact_page() -> None:
    page = chunk("About us", "https://example.com/about")

    assert _contact_context([page]) == [page]


def test_service_context_excludes_navigation_only_chunks() -> None:
    navigation = chunk(
        "Recruitment Service",
        "https://example.com/recruitment",
        "* [ ] ( https : / / example . com / world-tv-go ) "
        "* [ ] ( https : / / example . com / mobile )",
    )
    description = chunk(
        "World TV Go",
        "https://example.com/world-tv-go",
        "World TV Go offers live TV and video on demand.",
    )

    assert _service_context([navigation, description]) == [description]
