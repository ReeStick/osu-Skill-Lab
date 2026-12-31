import asyncio
from datetime import UTC, datetime
from typing import cast
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from osu_skill_lab.application.batches import BatchRequest, BatchService
from osu_skill_lab.application.mirror_import import MirrorImportService
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure import accounts, job_repository, processing_control
from osu_skill_lab.infrastructure.account_models import ProcessingControl
from osu_skill_lab.infrastructure.database import Database
from osu_skill_lab.infrastructure.job_models import AnalysisJob
from osu_skill_lab.infrastructure.rabbitmq import RabbitBroker
from osu_skill_lab.main import create_app
from osu_skill_lab.workers.dispatcher import dispatch_once
from osu_skill_lab.workers.import_worker import ImportWorker

pytestmark = pytest.mark.integration


async def test_login_admin_roles_pause_and_archive(
    migrated_engine: AsyncEngine, database_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = database_settings.model_copy(
        update={
            "osu_client_id": 1,
            "osu_client_secret": SecretStr("test"),
            "osu_redirect_uri": "http://127.0.0.1:8000/lab/auth/callback",
            "owner_osu_id": 100,
        }
    )

    async def identity(settings: Settings, code: str) -> accounts.Profile:
        return accounts.Profile(id=int(code), username="QA " + code)

    async def scan() -> str:
        return "2027_01_01_osu_files"

    monkeypatch.setattr(accounts, "identity", identity)
    monkeypatch.setattr(processing_control, "find_archive", scan)
    app = create_app(config)
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        transport = httpx.ASGITransport(app=app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as owner,
            httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as member,
        ):
            assert (await owner.get("/lab/api/admin/control")).status_code == 401

            async def sign_in(client: httpx.AsyncClient, code: str) -> str:
                begin = await client.get("/lab/auth/login")
                assert begin.status_code == 307
                params = parse_qs(urlsplit(begin.headers["location"]).query)
                assert params["scope"] == ["identify"]
                state = params["state"][0]
                cookie = client.cookies["mattern_state"]
                invalid = await client.get(
                    "/lab/auth/callback", params={"state": "x" * 43, "code": code}
                )
                assert invalid.headers["location"].endswith("login=invalid")
                client.cookies.set("mattern_state", cookie, domain="127.0.0.1", path="/")
                result = await client.get(
                    "/lab/auth/callback", params={"state": state, "code": code}
                )
                assert result.headers["location"].endswith("login=ok")
                assert "HttpOnly" in result.headers["set-cookie"]
                client.cookies.set("mattern_state", cookie, domain="127.0.0.1", path="/")
                replay = await client.get(
                    "/lab/auth/callback", params={"state": state, "code": code}
                )
                assert replay.headers["location"].endswith("login=invalid")
                return str((await client.get("/lab/api/account")).json()["csrf"])

            owner_headers = {"X-Mattern-CSRF": await sign_in(owner, "100")}
            member_headers = {"X-Mattern-CSRF": await sign_in(member, "200")}
            assert (await owner.get("/lab/api/account")).json()["user"]["owner"]
            assert (await member.get("/lab/api/admin/control")).status_code == 403
            assert (
                await member.post(
                    "/lab/api/admin/control", json={"paused": True}, headers=member_headers
                )
            ).status_code == 403
            assert (
                await owner.post("/lab/api/admin/control", json={"paused": True})
            ).status_code == 403
            pause = await owner.post(
                "/lab/api/admin/control", json={"paused": True}, headers=owner_headers
            )
            assert pause.json()["paused"]
            async with app.state.database.session() as session:
                assert await processing_control.processing_paused(session)
                assert (await session.get(ProcessingControl, 1)).paused
            assert (await member.post("/analyses", content=b"test")).status_code == 503
            assert (await owner.post("/lab/api/admin/archive/scan", headers=owner_headers)).json()[
                "latest_archive"
            ] == "2027_01_01_osu_files"
            assert (
                await owner.post("/lab/api/admin/archive/scan", headers=owner_headers)
            ).status_code == 429
            grant = await owner.post(
                "/lab/api/admin/users", json={"osu_id": 200, "admin": True}, headers=owner_headers
            )
            assert grant.json()["admin"]
            assert (await member.get("/lab/api/admin/control")).status_code == 200
            assert (
                await member.post(
                    "/lab/api/admin/users",
                    json={"osu_id": 100, "admin": False},
                    headers=member_headers,
                )
            ).status_code == 409
            assert not (
                await member.post(
                    "/lab/api/admin/control", json={"paused": False}, headers=member_headers
                )
            ).json()["paused"]
            assert (
                await owner.post(
                    "/lab/api/admin/users",
                    json={"osu_id": 200, "admin": False},
                    headers=owner_headers,
                )
            ).status_code == 200
            assert (await member.get("/lab/api/admin/control")).status_code == 403
            assert (
                await owner.post("/lab/api/account/logout", headers=owner_headers)
            ).status_code == 204
            assert (await owner.get("/lab/api/admin/control")).status_code == 401


async def test_pause_fences_new_claims_and_preserves_delivery(
    migrated_engine: AsyncEngine, database_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = Database(database_settings)
    db.session_factory.configure(bind=migrated_engine)
    try:
        await BatchService(db).submit(
            BatchRequest.model_validate({"items": [{"beatmap_id": 1}]}), uuid4()
        )
        broker = AsyncMock(spec=RabbitBroker)
        async with db.session() as session, session.begin():
            state = await session.get(ProcessingControl, 1)
            assert state
            state.paused = True
            # This test checks the pause gate, independent of host clock jumps.
            ready = datetime(2000, 1, 1, tzinfo=UTC)
            await session.execute(update(AnalysisJob).values(run_after=ready, delivery_after=ready))
        assert await dispatch_once(db, cast(RabbitBroker, broker)) == 0
        broker.publish.assert_not_called()
        claim = AsyncMock(return_value=None)
        monkeypatch.setattr(job_repository, "claim", claim)
        worker = ImportWorker(db, cast(MirrorImportService, AsyncMock()))
        task = asyncio.create_task(worker.process(1))
        try:
            await asyncio.sleep(0.2)
            assert not task.done()
            claim.assert_not_awaited()
            async with db.session() as session, session.begin():
                state = await session.get(ProcessingControl, 1)
                assert state
                state.paused = False
            await asyncio.wait_for(task, 5)
            claim.assert_awaited_once()
            assert await dispatch_once(db, cast(RabbitBroker, broker), limit=1) == 1
            broker.publish.assert_awaited_once()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    finally:
        await db.close()
