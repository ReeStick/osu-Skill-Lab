"""Login and privileged Mattern controls."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, cast

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.api.dependencies import get_session
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure import accounts, ppy_archive, processing_control
from osu_skill_lab.infrastructure.account_models import Account, ProcessingControl
from osu_skill_lab.infrastructure.job_models import CatalogueSync

router = APIRouter(prefix="/lab", tags=["accounts"])
Session = Annotated[AsyncSession, Depends(get_session)]
COOKIE = "mattern_session"
STATE = "mattern_state"


def settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def set_cookie(response: Response, request: Request, key: str, value: str, seconds: int) -> None:
    response.set_cookie(
        key,
        value,
        max_age=seconds,
        httponly=True,
        samesite="lax",
        secure=(settings(request).osu_redirect_uri or "").startswith("https://"),
    )


def callback_result(status: str) -> RedirectResponse:
    result = RedirectResponse(
        "/lab?login=" + status,
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    result.delete_cookie(STATE)
    return result


@router.get("/auth/login")
async def start_login(request: Request, session: Session) -> Response:
    config = settings(request)
    if not accounts.configured(config):
        return callback_result("unavailable")
    state = await accounts.new_state(session)
    result = RedirectResponse(
        accounts.authorize_url(config, state), headers={"Cache-Control": "no-store"}
    )
    set_cookie(result, request, STATE, state, accounts.STATE_SECONDS)
    return result


@router.get("/auth/callback")
async def complete_login(
    request: Request, session: Session, code: str = "", state: str = "", error: str = ""
) -> Response:
    config = settings(request)
    expected = request.cookies.get(STATE, "")
    if (
        not accounts.configured(config)
        or len(state) != 43
        or len(expected) != 43
        or not secrets.compare_digest(state.encode(), expected.encode())
        or not await accounts.consume_state(session, state)
    ):
        return callback_result("invalid")
    if error or not code or len(code) > 8192:
        return callback_result("cancelled")
    try:
        profile = await accounts.identity(config, code)
    except accounts.LoginError:
        return callback_result("failed")
    token = await accounts.login(session, profile, request.cookies.get(COOKIE))
    result = callback_result("ok")
    set_cookie(result, request, COOKIE, token, accounts.SESSION_SECONDS)
    return result


class AccountView(BaseModel):
    osu_id: int
    username: str
    avatar_url: str
    admin: bool
    owner: bool


def view(account: Account, config: Settings) -> AccountView:
    return AccountView(
        osu_id=account.osu_id,
        username=account.username,
        avatar_url=account.avatar_url,
        admin=accounts.is_admin(account, config),
        owner=account.osu_id == config.owner_osu_id,
    )


class SessionView(BaseModel):
    login_available: bool
    user: AccountView | None = None
    csrf: str | None = None


@router.get("/api/account")
async def current_account(request: Request, response: Response, session: Session) -> SessionView:
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(COOKIE)
    account = await accounts.account_for(session, token)
    config = settings(request)
    return SessionView(
        login_available=accounts.configured(config),
        user=view(account, config) if account else None,
        csrf=accounts.csrf_token(token) if account and token else None,
    )


async def authenticated(request: Request, session: Session) -> Account:
    account = await accounts.account_for(session, request.cookies.get(COOKIE))
    if account is None:
        raise HTTPException(401, "Login required")
    if request.method != "GET":
        expected = accounts.csrf_token(request.cookies[COOKIE])
        if not secrets.compare_digest(
            request.headers.get("X-Mattern-CSRF", "").encode(), expected.encode()
        ):
            raise HTTPException(403, "Invalid CSRF token")
    return account


async def administrator(
    request: Request, account: Annotated[Account, Depends(authenticated)]
) -> Account:
    if not accounts.is_admin(account, settings(request)):
        raise HTTPException(403, "Administrator required")
    return account


@router.post("/api/account/logout", status_code=204)
async def sign_out(
    request: Request, session: Session, account: Annotated[Account, Depends(authenticated)]
) -> Response:
    await accounts.logout(session, request.cookies[COOKIE])
    result = Response(status_code=204)
    result.delete_cookie(COOKIE)
    return result


Admin = Annotated[Account, Depends(administrator)]


class ControlView(BaseModel):
    paused: bool
    active_archive: str
    latest_archive: str | None
    scan_at: datetime | None
    scan_issue: str | None
    sync_issue: str | None


async def control_view(session: AsyncSession) -> ControlView:
    state = await session.get(ProcessingControl, 1)
    sync = await session.get(CatalogueSync, 1)
    assert state
    return ControlView(
        paused=state.paused,
        active_archive=sync.archive if sync else ppy_archive.NAME,
        latest_archive=state.latest_archive,
        scan_at=state.scan_at,
        scan_issue=state.scan_issue,
        sync_issue=sync.issue if sync else None,
    )


@router.get("/api/admin/control")
async def read_control(session: Session, admin: Admin, response: Response) -> ControlView:
    response.headers["Cache-Control"] = "no-store"
    return await control_view(session)


class PauseRequest(BaseModel):
    paused: bool


@router.post("/api/admin/control")
async def set_control(body: PauseRequest, session: Session, admin: Admin) -> ControlView:
    state = await session.get(ProcessingControl, 1, with_for_update=True)
    assert state
    state.paused = body.paused
    state.updated_at = datetime.now(UTC)
    await session.commit()
    return await control_view(session)


@router.post("/api/admin/archive/scan")
async def scan_archive(session: Session, admin: Admin) -> ControlView:
    state = await session.get(ProcessingControl, 1, with_for_update=True)
    assert state
    now = datetime.now(UTC)
    if state.scan_at and now - state.scan_at < timedelta(seconds=60):
        raise HTTPException(429, "Archive scan cooldown", headers={"Retry-After": "60"})
    state.scan_at = now
    state.scan_issue = "scanning"
    await session.commit()
    latest = None
    issue = None
    try:
        latest = await processing_control.find_archive()
    except httpx.HTTPStatusError as exc:
        issue = f"archive_http_{exc.response.status_code}"
    except (httpx.HTTPError, ValueError):
        issue = "archive_unavailable"
    state = await session.get(ProcessingControl, 1, with_for_update=True, populate_existing=True)
    assert state
    if state.scan_at == now:
        if latest:
            state.latest_archive = latest
        state.scan_issue = issue
        await session.commit()
    return await control_view(session)


@router.post("/api/admin/archive/retry")
async def retry_archive(session: Session, admin: Admin) -> ControlView:
    state = await session.get(CatalogueSync, 1, with_for_update=True)
    if state and state.issue:
        state.issue = None
    await session.commit()
    return await control_view(session)


@router.get("/api/admin/users")
async def users(
    request: Request,
    session: Session,
    admin: Admin,
    response: Response,
    after: Annotated[int, Query(ge=0)] = 0,
) -> list[AccountView]:
    response.headers["Cache-Control"] = "no-store"
    records = await session.scalars(
        select(Account).where(Account.osu_id > after).order_by(Account.osu_id).limit(100)
    )
    return [view(row, settings(request)) for row in records]


class GrantRequest(BaseModel):
    osu_id: int = Field(strict=True, gt=0, le=10**12)
    admin: bool


@router.post("/api/admin/users")
async def change_role(
    body: GrantRequest, request: Request, session: Session, admin: Admin
) -> AccountView:
    config = settings(request)
    if body.osu_id == config.owner_osu_id:
        raise HTTPException(409, "Owner role cannot be changed")
    target = await session.get(Account, body.osu_id, with_for_update=True)
    if target is None:
        raise HTTPException(404, "User must sign in first")
    target.admin = body.admin
    await session.commit()
    return view(target, config)
