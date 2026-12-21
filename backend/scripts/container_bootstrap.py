"""Create the first dashboard user when starting with an empty database."""

import asyncio
import os

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.models import User
from ragbot.passwords import hash_password
from ragbot.settings import get_settings


async def main() -> None:
    engine = create_engine_for_url(get_settings().database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with database_session_scope(factory) as session:
            if await session.scalar(select(func.count()).select_from(User)):
                print("Existing dashboard account retained.")
                return
            email = os.getenv("RAGBOT_ADMIN_EMAIL", "admin@ragbot.local").strip().casefold()
            password = os.getenv("RAGBOT_ADMIN_PASSWORD", "")
            if not password:
                raise RuntimeError("Set RAGBOT_ADMIN_PASSWORD to initialize a fresh dashboard.")
            session.add(
                User(
                    email=email,
                    password_hash=hash_password(password),
                    full_name="Administrator",
                    status="active",
                )
            )
            print(f"Dashboard account: {email}")
            print(f"Dashboard password: {password}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
