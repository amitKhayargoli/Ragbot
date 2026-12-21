from ragbot.chunking import chunk_document, chunk_markdown, remove_navigation_link_lists


def test_chunking_preserves_heading_and_overlap() -> None:
    markdown = "# Support\n" + " ".join(f"word{index}" for index in range(25))
    chunks = chunk_markdown(markdown, target_tokens=10, max_tokens=12, overlap_tokens=2)
    assert len(chunks) == 3
    assert all(chunk.section_heading == "Support" for chunk in chunks)
    assert chunks[0].content.split()[-2:] == chunks[1].content.split()[:2]


def test_chunking_ignores_empty_markdown() -> None:
    assert chunk_markdown("  \n") == []


def test_chunking_preserves_original_punctuation_numbers_and_whitespace() -> None:
    markdown = (
        "# Pricing\n"
        "The Starter plan costs $1,200 per year, billed annually.\n"
        "Cancel anytime via support@example.com.\n\n"
        "Enterprise plans are quoted per seat."
    )
    chunks = chunk_markdown(markdown, target_tokens=20, max_tokens=30, overlap_tokens=4)
    joined = "\n\n".join(chunk.content for chunk in chunks)

    assert "$1,200" in joined
    assert "support@example.com." in joined
    assert "billed annually." in joined
    assert "word ." not in joined
    assert all(chunk.section_heading == "Pricing" for chunk in chunks)


def test_chunking_splits_on_sentences_and_overlaps_at_boundaries() -> None:
    markdown = " ".join(f"Sentence {index} is here." for index in range(12))
    chunks = chunk_markdown(markdown, target_tokens=12, max_tokens=18, overlap_tokens=5)

    assert len(chunks) > 1
    assert all(chunk.token_count <= 18 for chunk in chunks)
    for chunk in chunks:
        assert chunk.content.startswith("Sentence ")
        assert chunk.content.endswith("is here.")
    first_sentences = chunks[0].content.split(". ")
    second_sentences = chunks[1].content.split(". ")
    assert first_sentences[-1].rstrip(".") == second_sentences[0]


def test_chunking_splits_oversized_sentences_without_breaking_words() -> None:
    markdown = " ".join(f"word{index}" for index in range(40))
    chunks = chunk_markdown(markdown, target_tokens=12, max_tokens=16, overlap_tokens=3)

    assert all(chunk.token_count <= 16 for chunk in chunks)
    for chunk in chunks:
        assert all(token.startswith("word") for token in chunk.content.split())


def test_chunking_tracks_pdf_page_numbers_and_never_crosses_pages() -> None:
    markdown = (
        "<!-- page: 1 -->\n"
        "First page explains installation steps in detail.\n\n"
        "<!-- page: 3 -->\n"
        "Third page covers troubleshooting and support.\n"
    )
    chunks = chunk_document(markdown)

    assert [chunk.page_start for chunk in chunks] == [1, 3]
    assert [chunk.page_end for chunk in chunks] == [1, 3]
    assert "installation" in chunks[0].content
    assert "troubleshooting" in chunks[1].content


def test_chunking_merges_a_tiny_tail_into_the_previous_chunk() -> None:
    markdown = "First paragraph has a few words.\n\nSecond paragraph is very short."
    chunks = chunk_markdown(
        markdown, target_tokens=50, max_tokens=60, overlap_tokens=0, min_tokens=10
    )

    assert len(chunks) == 1
    assert "First paragraph" in chunks[0].content
    assert "very short." in chunks[0].content


def test_chunking_stays_within_the_answer_context_budget() -> None:
    from ragbot.settings import Settings

    settings = Settings()
    markdown = " ".join(f"Sentence {index} about the product." for index in range(200))
    chunks = chunk_markdown(markdown)
    assert max(chunk.token_count for chunk in chunks) <= 800
    # Retrieved context is capped by characters, which fits well inside the model window.
    assert settings.retrieval_max_context_characters // 4 < settings.llm_context_length


def test_website_footer_links_do_not_replace_the_service_description() -> None:
    markdown = (
        "World TV Go offers live TV and video on demand.\n"
        "Solution & Services[* OTT](https://example.com/ott)"
        "[* FinTech](https://example.com/fintech)"
        "[* Cloud](https://example.com/cloud)"
        "[* Playout](https://example.com/playout)\n"
    )

    assert remove_navigation_link_lists(markdown) == (
        "World TV Go offers live TV and video on demand."
    )
