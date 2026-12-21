"""Create or update a Ragbot dashboard user.

Usage:
  cd backend
  uv run python scripts/create_dashboard_user.py \
    --email admin@example.com --full-name "Administrator"

The password is prompted securely unless --password is supplied.
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.models import User
from ragbot.passwords import hash_password
from ragbot.settings import get_settings


async def _run(email: str, password: str, full_name: str, update: bool) -> None:
    normalized_email = email.strip().casefold()
    engine = create_engine_for_url(get_settings().database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with database_session_scope(factory) as session:
            user = await session.scalar(
                select(User).where(func.lower(User.email) == normalized_email)
            )
            if user is None:
                session.add(
                    User(
                        email=normalized_email,
                        password_hash=hash_password(password),
                        full_name=full_name,
                        status="active",
                    )
                )
                print(f"Created dashboard user {normalized_email}")
            elif update:
                user.password_hash = hash_password(password)
                user.full_name = full_name
                user.status = "active"
                print(f"Updated dashboard user {normalized_email}")
            else:
                raise RuntimeError(
                    f"Dashboard user {normalized_email} already exists; pass --update to change it."
                )
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or update a Ragbot dashboard user.")
    parser.add_argument("--email", required=True, help="Dashboard login email.")
    parser.add_argument("--full-name", default="Administrator", help="Display name.")
    parser.add_argument("--password", help="Password (prompted if omitted).")
    parser.add_argument("--update", action="store_true", help="Update an existing user.")
    args = parser.parse_args()
    password = args.password or getpass.getpass("Dashboard password: ")
    try:
        asyncio.run(_run(args.email, password, args.full_name, args.update))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
