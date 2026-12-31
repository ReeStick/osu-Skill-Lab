"""osu! identity exchange and server-side session credentials."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.account_models import Account, LoginSession, OAuthState

SESSION_SECONDS = 7 * 86400
STATE_SECONDS = 600


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def csrf_token(value: str) -> str:
    return digest("mattern-csrf:" + value).hex()


def configured(settings: Settings) -> bool:
    return bool(settings.osu_client_id and settings.osu_client_secret and settings.osu_redirect_uri)


def authorize_url(settings: Settings, state: str) -> str:
    return "https://osu.ppy.sh/oauth/authorize?" + urlencode(
        {
            "client_id": str(settings.osu_client_id),
            "response_type": "code",
            "redirect_uri": settings.osu_redirect_uri or "",
            "scope": "identify",
            "state": state,
        }
    )


class Profile(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    id: int = Field(strict=True, gt=0, le=10**12)
    username: str = Field(min_length=1, max_length=128)
    avatar_url: str = Field(default="", max_length=1024)


class AccessToken(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    access_token: SecretStr


class LoginError(Exception):
    pass


async def identity(settings: Settings, code: str) -> Profile:
    assert settings.osu_client_secret and settings.osu_redirect_uri
    try:
        async with httpx.AsyncClient(
            timeout=settings.osu_timeout_seconds, follow_redirects=False, trust_env=False
        ) as client:
            response = await client.post(
                "https://osu.ppy.sh/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": str(settings.osu_client_id),
                    "client_secret": settings.osu_client_secret.get_secret_value(),
                    "redirect_uri": settings.osu_redirect_uri,
                    "code": code,
                },
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            token = AccessToken.model_validate_json(
                response.content
            ).access_token.get_secret_value()
            if not token or len(token) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in token):
                raise LoginError("Invalid OAuth token")
            response = await client.get(
                "https://osu.ppy.sh/api/v2/me",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            )
            response.raise_for_status()
            return Profile.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError, ValueError):
        raise LoginError("osu! login failed") from None


async def new_state(session: AsyncSession) -> str:
    await session.execute(delete(OAuthState).where(OAuthState.expires_at <= func.now()))
    state = secrets.token_urlsafe(32)
    session.add(
        OAuthState(
            digest=digest(state), expires_at=datetime.now(UTC) + timedelta(seconds=STATE_SECONDS)
        )
    )
    await session.commit()
    return state


async def consume_state(session: AsyncSession, state: str) -> bool:
    matched = await session.scalar(
        delete(OAuthState)
        .where(OAuthState.digest == digest(state), OAuthState.expires_at > func.now())
        .returning(OAuthState.digest)
    )
    await session.commit()
    return matched is not None


async def login(session: AsyncSession, profile: Profile, previous: str | None) -> str:
    if previous:
        await session.execute(delete(LoginSession).where(LoginSession.digest == digest(previous)))
    await session.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
    fields = dict(username=profile.username, avatar_url=profile.avatar_url)
    await session.execute(
        insert(Account)
        .values(osu_id=profile.id, **fields)
        .on_conflict_do_update(index_elements=[Account.osu_id], set_=fields)
    )
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            digest=digest(token),
            osu_id=profile.id,
            expires_at=datetime.now(UTC) + timedelta(seconds=SESSION_SECONDS),
        )
    )
    await session.commit()
    return token


async def account_for(session: AsyncSession, token: str | None) -> Account | None:
    if not token or len(token) != 43:
        return None
    result: Account | None = await session.scalar(
        select(Account)
        .join(LoginSession)
        .where(LoginSession.digest == digest(token), LoginSession.expires_at > func.now())
    )
    return result


def is_admin(account: Account, settings: Settings) -> bool:
    return account.admin or account.osu_id == settings.owner_osu_id


async def logout(session: AsyncSession, token: str) -> None:
    await session.execute(delete(LoginSession).where(LoginSession.digest == digest(token)))
    await session.commit()
