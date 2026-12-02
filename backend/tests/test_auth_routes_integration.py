import hashlib
import os
import uuid
from datetime import timedelta

import asyncpg
import httpx
import pytest

from ragbot.main import create_app
from ragbot.passwords import hash_password
from ragbot.settings import get_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with the Compose database running.",
)

OWNER_URL = os.getenv(
    "TEST_OWNER_DATABASE_URL",
    "postgresql://ragbot_owner:ragbot_owner@127.0.0.1:15432/ragbot",
)
APP_URL = os.getenv(
    "TEST_APP_DATABASE_URL",
    "postgresql+asyncpg://ragbot_app:ragbot_app@127.0.0.1:15432/ragbot",
)


async def _owner_execute(statement: str, *arguments: object) -> str:
    connection = await asyncpg.connect(OWNER_URL)
    try:
        return await connection.execute(statement, *arguments)
    finally:
        await connection.close()


async def _owner_fetchrow(statement: str, *arguments: object) -> asyncpg.Record | None:
    connection = await asyncpg.connect(OWNER_URL)
    try:
        return await connection.fetchrow(statement, *arguments)
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_login_current_user_and_logout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", APP_URL)
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    get_settings.cache_clear()

    user_id = uuid.uuid4()
    await _owner_execute(
        "INSERT INTO users (id, email, password_hash, full_name, status) "
        "VALUES ($1, $2, $3, $4, 'active')",
        user_id,
        "owner@example.com",
        hash_password("a strong local password"),
        "Dashboard Owner",
    )

    try:
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://test"
            ) as client,
        ):
            health = await client.get("/api/v1/health/live")
            assert health.status_code == 200

            for protected_path in (
                "/api/v1/chatbots",
                "/api/v1/deployments",
                "/api/v1/knowledge-bases",
            ):
                anonymous = await client.get(protected_path)
                assert anonymous.status_code == 401

            wrong_password = await client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "wrong"},
            )
            missing_user = await client.post(
                "/api/v1/auth/login",
                json={"email": "missing@example.com", "password": "wrong"},
            )
            assert wrong_password.status_code == 401
            assert wrong_password.json() == missing_user.json()

            logged_in = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": "  OWNER@EXAMPLE.COM ",
                    "password": "a strong local password",
                },
            )
            assert logged_in.status_code == 200
            assert logged_in.json() == {
                "id": str(user_id),
                "email": "owner@example.com",
                "full_name": "Dashboard Owner",
            }

            set_cookie = logged_in.headers["set-cookie"]
            assert "ragbot_session=" in set_cookie
            assert "HttpOnly" in set_cookie
            assert "Secure" in set_cookie
            assert "SameSite=lax" in set_cookie
            assert "Max-Age=1296000" in set_cookie
            assert "Domain=" not in set_cookie

            token = client.cookies["ragbot_session"]
            stored_session = await _owner_fetchrow(
                "SELECT token_hash, created_at, expires_at, revoked_at "
                "FROM user_sessions WHERE user_id=$1",
                user_id,
            )
            assert stored_session is not None
            assert stored_session["token_hash"] == hashlib.sha256(token.encode()).digest()
            assert stored_session["revoked_at"] is None
            lifetime = stored_session["expires_at"] - stored_session["created_at"]
            assert timedelta(days=14, hours=23) < lifetime <= timedelta(days=15)

            current_user = await client.get("/api/v1/auth/me")
            assert current_user.status_code == 200
            assert current_user.json() == logged_in.json()

            for protected_path in (
                "/api/v1/chatbots",
                "/api/v1/deployments",
                "/api/v1/knowledge-bases",
            ):
                authenticated = await client.get(protected_path)
                assert authenticated.status_code == 200

            await _owner_execute("UPDATE users SET status='disabled' WHERE id=$1", user_id)

            disabled_session = await client.get("/api/v1/auth/me")
            assert disabled_session.status_code == 401

            disabled_dashboard = await client.get("/api/v1/chatbots")
            assert disabled_dashboard.status_code == 401

            disabled_login = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": "owner@example.com",
                    "password": "a strong local password",
                },
            )
            assert disabled_login.status_code == 401
            assert disabled_login.json() == wrong_password.json()

            logged_out = await client.post("/api/v1/auth/logout")
            assert logged_out.status_code == 204
            assert "ragbot_session" not in client.cookies

            after_logout = await client.get(
                "/api/v1/auth/me",
                headers={"cookie": f"ragbot_session={token}"},
            )
            assert after_logout.status_code == 401

            stored_session = await _owner_fetchrow(
                "SELECT revoked_at FROM user_sessions WHERE user_id=$1",
                user_id,
            )
            assert stored_session is not None
            assert stored_session["revoked_at"] is not None
    finally:
        await _owner_execute("DELETE FROM users WHERE id=$1", user_id)
        get_settings.cache_clear()
