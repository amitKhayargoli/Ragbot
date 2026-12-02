from ragbot.chunking import chunk_markdown


def test_chunking_preserves_heading_and_overlap() -> None:
    markdown = "# Support\n" + " ".join(f"word{index}" for index in range(25))
    chunks = chunk_markdown(markdown, target_tokens=10, max_tokens=12, overlap_tokens=2)
    assert len(chunks) == 3
    assert all(chunk.section_heading == "Support" for chunk in chunks)
    assert chunks[0].content.split()[-2:] == chunks[1].content.split()[:2]


def test_chunking_ignores_empty_markdown() -> None:
    assert chunk_markdown("  \n") == []
