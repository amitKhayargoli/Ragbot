import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ragbot.dependencies import database_session
from ragbot.models import User, UserSession
from ragbot.passwords import hash_password, password_hash_needs_rehash, verify_password
from ragbot.settings import get_settings

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])
Database = Annotated[AsyncSession, Depends(database_session)]

SESSION_COOKIE_NAME = "ragbot_session"
SESSION_LIFETIME = timedelta(days=15)
_DUMMY_PASSWORD_HASH = hash_password("not-a-real-user-password")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().casefold()


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "invalid_session", "message": "Authentication is required."},
    )


def _set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        expires=expires_at,
        path="/",
        secure=get_settings().session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _delete_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=get_settings().session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


async def _authenticated_session(
    request: Request,
    session: AsyncSession,
) -> tuple[UserSession, User]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise _unauthorized()

    result = await session.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == _token_hash(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > func.now(),
            User.status == "active",
        )
    )
    authenticated = result.one_or_none()
    if authenticated is None:
        raise _unauthorized()
    return authenticated


async def require_dashboard_user(request: Request, session: Database) -> User:
    """Require an active dashboard session and return its user."""
    _, user = await _authenticated_session(request, session)
    return user


@router.post("/login", response_model=UserResponse)
async def login(payload: LoginRequest, response: Response, session: Database) -> User:
    result = await session.execute(select(User).where(func.lower(User.email) == payload.email))
    user = result.scalar_one_or_none()
    password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_matches = verify_password(payload.password, password_hash)

    if user is None or user.status != "active" or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "Invalid email or password."},
        )

    if password_hash_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    token = secrets.token_urlsafe(32)
    created_at = datetime.now(UTC)
    expires_at = created_at + SESSION_LIFETIME
    session.add(
        UserSession(
            user_id=user.id,
            token_hash=_token_hash(token),
            created_at=created_at,
            expires_at=expires_at,
        )
    )
    _set_session_cookie(response, token, expires_at)
    return user


@router.get("/me", response_model=UserResponse)
async def current_user(request: Request, session: Database) -> User:
    _, user = await _authenticated_session(request, session)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, session: Database) -> Response:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        await session.execute(
            update(UserSession)
            .where(UserSession.token_hash == _token_hash(token), UserSession.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
    _delete_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
