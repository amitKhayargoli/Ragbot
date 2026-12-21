"""Helpers for integration tests running against MySQL 9."""

import os
import uuid
from datetime import UTC, datetime
from typing import Any

import asyncmy
from sqlalchemy.engine import make_url

OWNER_DATABASE_URL = os.getenv(
    "TEST_OWNER_DATABASE_URL",
    "mysql+asyncmy://root:ragbot_root@127.0.0.1:13306/ragbot",
)
APP_DATABASE_URL = os.getenv(
    "TEST_APP_DATABASE_URL",
    "mysql+asyncmy://ragbot_app:ragbot_app@127.0.0.1:13306/ragbot",
)


def with_database(url: str, database: str) -> str:
    parsed = make_url(url)
    return parsed.set(database=database).render_as_string(hide_password=False)


def async_url(url: str) -> str:
    if url.startswith("mysql://"):
        return "mysql+asyncmy://" + url[len("mysql://") :]
    return url


def _adapt(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return value.hex
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


_UNSET = object()


async def _connect(database: Any = _UNSET) -> Any:
    parsed = make_url(OWNER_DATABASE_URL)
    if database is _UNSET:
        database = parsed.database
    return await asyncmy.connect(
        host=parsed.host,
        port=parsed.port or 3306,
        user=parsed.username,
        password=parsed.password or "",
        database=database,
        allow_public_key_retrieval=True,
        autocommit=True,
    )


async def owner_execute(statement: str, *arguments: object) -> str:
    connection = await _connect()
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(statement, tuple(_adapt(item) for item in arguments) or None)
            return str(cursor.rowcount)
    finally:
        connection.close()


async def _fetch(statement: str, *arguments: object) -> list[dict[str, Any]]:
    connection = await _connect()
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(statement, tuple(_adapt(item) for item in arguments) or None)
            rows = await cursor.fetchall()
            columns = [description[0] for description in cursor.description or []]
            return [dict(zip(columns, row, strict=True)) for row in rows]
    finally:
        connection.close()


async def owner_fetchrow(statement: str, *arguments: object) -> dict[str, Any] | None:
    rows = await _fetch(statement, *arguments)
    return rows[0] if rows else None


async def owner_fetchall(statement: str, *arguments: object) -> list[dict[str, Any]]:
    return await _fetch(statement, *arguments)


async def create_database(name: str) -> None:
    connection = await _connect(database=None)
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(
                f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        connection.close()


async def drop_database(name: str) -> None:
    connection = await _connect(database=None)
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(f"DROP DATABASE IF EXISTS `{name}`")
    finally:
        connection.close()
