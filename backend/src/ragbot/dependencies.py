from collections.abc import AsyncIterator

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ragbot.database import database_session_scope


async def database_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    if not isinstance(factory, async_sessionmaker):
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    async with database_session_scope(factory) as session:
        yield session
