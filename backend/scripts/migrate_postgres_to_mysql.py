"""Copy Ragbot's PostgreSQL data into a fresh MySQL 9 database.

Usage: uv run --group migration python scripts/migrate_postgres_to_mysql.py
       [--source URL] [--target URL] [--replace]

Run `alembic upgrade head` against the MySQL target first. The source database
must be the PostgreSQL schema at revision 20261202_0008 (or compatible).
"""

import argparse
import asyncio
import json
import os
import uuid
from datetime import UTC, datetime
from typing import Any

import asyncpg  # type: ignore[import-untyped]
from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ragbot.database import create_engine_for_url, database_session_scope
from ragbot.models import (
    Chatbot,
    ChunkEmbedding,
    Deployment,
    Document,
    DocumentChunk,
    DocumentVersion,
    EmbeddingSet,
    KnowledgeBase,
    User,
    UserSession,
    WebsiteCrawlRun,
    WebsiteSource,
    WebsiteSourcePage,
)
from ragbot.settings import get_settings

DEFAULT_SOURCE = "postgresql://ragbot_owner:ragbot_owner@127.0.0.1:15432/ragbot"

ORDERED_MODELS = [
    User,
    UserSession,
    KnowledgeBase,
    Chatbot,
    Deployment,
    WebsiteSource,
    WebsiteCrawlRun,
    WebsiteSourcePage,
    Document,
    DocumentVersion,
    DocumentChunk,
    EmbeddingSet,
    ChunkEmbedding,
]
JSON_COLUMNS = {
    "chatbots": {"configuration"},
    "deployments": {"allowed_origins", "configuration"},
    "website_sources": {"configuration"},
    "document_chunks": {"metadata"},
}
VECTOR_COLUMNS = {"chunk_embeddings": {"embedding"}}


def _convert(table: str, column: str, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value
    if column in JSON_COLUMNS.get(table, set()):
        return json.loads(value) if isinstance(value, str) else value
    if column in VECTOR_COLUMNS.get(table, set()):
        return json.loads(value) if isinstance(value, str) else list(value)
    if isinstance(value, memoryview):
        return bytes(value)
    return value


async def migrate(source: str, target: str, replace: bool, skip_existing: bool = False) -> None:
    connection = await asyncpg.connect(source)
    engine = create_engine_for_url(target)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with database_session_scope(factory) as session:
            if replace:
                for model in reversed(ORDERED_MODELS):
                    await session.execute(delete(model))
            else:
                existing = False
                for model in ORDERED_MODELS:
                    if await session.scalar(select(func.count()).select_from(model)):
                        existing = True
                        break
                if existing:
                    if skip_existing:
                        print("Target database already contains data; skipping seed import.")
                        return
                    raise RuntimeError(
                        "Target database already has rows; rerun with --replace to overwrite."
                    )
            for model in ORDERED_MODELS:
                table = model.__tablename__
                columns = [column.name for column in model.__table__.columns]
                query = (
                    f'SELECT {", ".join(f""" "{column}" """ for column in columns)} '
                    f'FROM "{table}"'
                )
                rows = await connection.fetch(query)
                payload = [
                    {column: _convert(table, column, row[column]) for column in columns}
                    for row in rows
                ]
                if payload:
                    await session.execute(insert(model), payload)
                print(f"{table}: copied {len(payload)} row(s)")
    finally:
        await connection.close()
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=os.getenv("POSTGRES_URL", DEFAULT_SOURCE))
    parser.add_argument("--target", default=get_settings().database_url)
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--skip-existing", action="store_true")
    arguments = parser.parse_args()
    asyncio.run(
        migrate(arguments.source, arguments.target, arguments.replace, arguments.skip_existing)
    )


if __name__ == "__main__":
    main()
