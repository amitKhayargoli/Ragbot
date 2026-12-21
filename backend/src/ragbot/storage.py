import asyncio
from pathlib import Path, PurePosixPath

from ragbot.settings import Settings


class TextStorage:
    def __init__(self, settings: Settings) -> None:
        self._root = settings.storage_path.resolve()

    def _path(self, key: str) -> Path:
        relative = PurePosixPath(key)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Storage key must be a safe relative path.")
        path = self._root.joinpath(*relative.parts).resolve()
        if path != self._root and self._root not in path.parents:
            raise ValueError("Storage key escapes the storage directory.")
        return path

    async def ensure_ready(self) -> None:
        await asyncio.to_thread(self._root.mkdir, parents=True, exist_ok=True)

    async def put_markdown(self, key: str, content: str) -> None:
        path = self._path(key)
        payload = content.encode("utf-8")

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)

        await asyncio.to_thread(write)

    async def get_text(self, key: str) -> str:
        payload = await asyncio.to_thread(self._path(key).read_bytes)
        return payload.decode("utf-8")

    async def put_bytes(self, key: str, content: bytes) -> None:
        path = self._path(key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        await asyncio.to_thread(write)

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def get_text_preview(self, key: str, max_bytes: int) -> tuple[str, int, bool]:
        path = self._path(key)

        def read_preview() -> tuple[bytes, int]:
            content_bytes = path.stat().st_size
            with path.open("rb") as handle:
                return handle.read(max_bytes), content_bytes

        payload, content_bytes = await asyncio.to_thread(read_preview)
        return (
            payload.decode("utf-8", errors="ignore"),
            content_bytes,
            content_bytes > len(payload),
        )


def get_text_storage() -> TextStorage:
    from ragbot.settings import get_settings

    return TextStorage(get_settings())
