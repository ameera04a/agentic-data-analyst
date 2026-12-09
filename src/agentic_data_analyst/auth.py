from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.models import User
from agentic_data_analyst.rate_limit import (
    guest_remaining,
    limit_auth,
    limit_guest_session,
)

router = APIRouter(tags=["Users"])
hasher = PasswordHasher()
# Unknown emails take the same password-verification path as registered users.
dummy_hash = hasher.hash("unused dummy credential")
bearer = HTTPBearer(auto_error=False)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=256)


class Registration(Credentials):
    password: SecretStr = Field(min_length=12, max_length=256)


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class GuestInfo(BaseModel):
    id: UUID
    account_type: Literal["guest"] = "guest"
    guest_expires_at: datetime


class GuestProfile(GuestInfo):
    remaining: int


def signing_key() -> str:
    if settings.jwt_secret is None:
        raise RuntimeError("Configure JWT_SECRET before starting the API.")
    return settings.jwt_secret.get_secret_value()


def unauthorized():
    return HTTPException(
        401, "Invalid credentials.", headers={"WWW-Authenticate": "Bearer"}
    )


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> UserInfo | GuestInfo:
    if credentials is None:
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials,
            signing_key(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        subject = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized() from None
    with SessionLocal() as session:
        user = session.get(User, subject)
        if user is None:
            raise unauthorized()
        if user.guest_expires_at is not None:
            if claims.get("kind") != "guest" or user.guest_expires_at <= datetime.now(
                UTC
            ):
                raise unauthorized()
            return GuestInfo(id=user.id, guest_expires_at=user.guest_expires_at)
        if claims.get("kind") == "guest":
            raise unauthorized()
        return UserInfo.model_validate(user)


Authenticated = Annotated[UserInfo | GuestInfo, Depends(current_user)]


@router.post("/auth/guest", response_model=Token, status_code=201)
def create_guest(request: Request):
    if not settings.guest_enabled:
        raise HTTPException(
            403, "Live guest access is disabled. Explore the public demo."
        )
    limit_guest_session(request.client.host if request.client else "unknown")
    expires = datetime.now(UTC) + timedelta(minutes=settings.guest_token_minutes)
    with SessionLocal.begin() as session:
        user = User(guest_expires_at=expires)
        session.add(user)
        session.flush()
        return Token(
            access_token=jwt.encode(
                {"sub": str(user.id), "exp": expires, "kind": "guest"},
                signing_key(),
                algorithm="HS256",
            )
        )


@router.post(
    "/auth/register",
    response_model=UserInfo,
    status_code=201,
    dependencies=[Depends(limit_auth)],
)
def register(payload: Registration):
    password_hash = hasher.hash(payload.password.get_secret_value())
    with SessionLocal.begin() as session:
        user = session.scalar(
            insert(User)
            .values(email=str(payload.email).lower(), password_hash=password_hash)
            .on_conflict_do_nothing(index_elements=[User.email])
            .returning(User)
        )
        if user is None:
            raise HTTPException(409, "Email already registered.")
        return UserInfo.model_validate(user)


@router.post("/auth/login", response_model=Token, dependencies=[Depends(limit_auth)])
def login(payload: Credentials):
    with SessionLocal() as session:
        user = session.scalar(
            select(User).where(User.email == str(payload.email).lower())
        )
    try:
        hasher.verify(
            user.password_hash if user else dummy_hash,
            payload.password.get_secret_value(),
        )
    except VerifyMismatchError:
        raise unauthorized() from None
    if user is None:
        raise unauthorized()
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    return Token(
        access_token=jwt.encode(
            {"sub": str(user.id), "exp": expires}, signing_key(), algorithm="HS256"
        )
    )


@router.get("/users/me", response_model=UserInfo | GuestProfile)
def me(user: Authenticated):
    if isinstance(user, GuestInfo):
        return GuestProfile(**user.model_dump(), remaining=guest_remaining(user.id))
    return user
