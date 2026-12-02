import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ragbot.settings import Settings
from ragbot.storage import TextStorage


@pytest.mark.asyncio
async def test_text_preview_truncates_on_utf8_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run_inline(function: Callable[..., Any], *args: object, **kwargs: object) -> Any:
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    storage = TextStorage(Settings(storage_path=tmp_path))
    await storage.ensure_ready()
    await storage.put_markdown("page.md", "abc€xy")

    text, content_bytes, truncated = await storage.get_text_preview("page.md", 5)

    assert text == "abc"
    assert content_bytes == len("abc€xy".encode())
    assert truncated is True


def test_storage_rejects_parent_traversal(tmp_path: Path) -> None:
    storage = TextStorage(Settings(storage_path=tmp_path))

    with pytest.raises(ValueError, match="safe relative path"):
        storage._path("../outside.md")
