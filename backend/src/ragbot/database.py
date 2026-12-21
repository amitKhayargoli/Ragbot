from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ragbot.settings import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    return create_engine_for_url(settings.database_url)


def create_engine_for_url(url: str) -> AsyncEngine:
    connect_args: dict[str, object] = {}
    if url.startswith("mysql+asyncmy"):
        # MySQL 9 defaults to caching_sha2_password; allow RSA key retrieval over loopback.
        connect_args["allow_public_key_retrieval"] = True
    return create_async_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=3600,
        connect_args=connect_args,
    )


def create_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(create_engine(settings), expire_on_commit=False)


@asynccontextmanager
async def session_scope(settings: Settings) -> AsyncIterator[AsyncSession]:
    factory = create_session_factory(settings)
    async with factory() as session:
        yield session


@asynccontextmanager
async def database_session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with factory() as session, session.begin():
        yield session
