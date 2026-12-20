import asyncio
import os
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.application.segment_preparation import segment_identity
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.segment_models import (
    SegmentCandidate,
    SegmentResult,
    SegmentWindow,
)
from osu_skill_lab.main import create_app
from tests.unit.test_difficulty import HEADER

pytestmark = pytest.mark.integration


@pytest.fixture
def reference() -> Path:
    value = os.getenv("OSU_REFERENCE_DLL")
    if not value:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned geometry reference")
    return Path(value)


def input_map() -> bytes:
    tight = [f"{40 + i * 18},100,{1000 + i * 80},1,0" for i in range(14)]
    wide = [f"{100 + 300 * (i % 2)},100,{7000 + i * 150},1,0" for i in range(6)]
    return (
        HEADER.replace("StackLeniency:0.7", "StackLeniency:0") + "\n".join(tight + wide)
    ).encode()


async def test_upload_search_same_window_and_timeline(
    migrated_engine: AsyncEngine, database_settings: Settings, reference: Path
) -> None:
    app = create_app(database_settings.model_copy(update={"segment_reference_dll": reference}))
    data = input_map()
    old = prepare_analysis(data.replace(b"1000,1,0", b"1001,1,0"))
    assert isinstance(old, PreparedAnalysis)
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        old_id = (await save_analysis(session, old)).record.id
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/analyses", content=data)
            assert response.status_code == 201, response.text
            result = response.json()
            assert result["segment_snapshots"][0]["status"] == "complete", result[
                "segment_snapshots"
            ]
            analysis_id = result["id"]
            timeline = f"/lab/api/analyses/{analysis_id}/segments"
            report = (await client.get(timeline)).json()
            assert report["status"] == "complete"
            assert len(report["windows"]) > 1 and report["candidates"]
            assert (await client.get(f"/lab/api/analyses/{old_id}/segments")).json() is None
            assert (await client.get(timeline + "?identity_sha256=" + "f" * 64)).json() is None
            search = "/lab/api/segments/search"
            count = (await client.get(search, params={"min_notes": 10})).json()
            assert count["covered_maps"] == 1 and count["catalogue_maps"] == 2
            assert count["rows"][0]["evidence"]["note_count"] >= 10
            spacing = (await client.get(search, params={"min_head_spacing_radii": 5})).json()
            assert len(spacing["rows"]) == 1
            combo = (
                await client.get(search, params={"min_notes": 10, "min_head_spacing_radii": 5})
            ).json()
            assert combo["rows"] == []
            candidate = (
                await client.get(search, params={"candidate": "jump", "min_notes": 5})
            ).json()
            hit = candidate["rows"][0]
            assert hit["row"]["analysis_id"] == analysis_id
            assert hit["evidence"] in report["candidates"]
            assert hit["identity_sha256"] == report["identity_sha256"]
            assert (
                await client.get(search, params={"candidate": "jump", "min_visible_heads": 1})
            ).status_code == 422
            assert (await client.get(search, params={"min_rate": "NaN"})).status_code == 422
            assert (await client.post("/analyses", content=data)).status_code == 200


async def test_recover_failed_and_preserve_versioned_rows(
    migrated_engine: AsyncEngine, reference: Path, tmp_path: Path
) -> None:
    data = input_map()
    failed = prepare_analysis(data, True, tmp_path / "absent.dll")
    success = prepare_analysis(data, True, reference)
    assert isinstance(failed, PreparedAnalysis) and isinstance(success, PreparedAnalysis)
    assert failed.segment_snapshot is not None and failed.segment_snapshot.status == "failed"
    assert success.segment_snapshot is not None and success.segment_snapshot.status == "complete"
    assert failed.segment_snapshot.identity_sha256 == success.segment_snapshot.identity_sha256
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)

    async def persist(prepared: PreparedAnalysis) -> bool:
        async with sessions() as session, session.begin():
            return (await save_analysis(session, prepared)).created

    assert await persist(failed)
    assert sorted(await asyncio.gather(persist(success), persist(success))) == [False, True]
    assert not await persist(failed)
    original = success.segment_snapshot
    config = {**original.configuration, "schema_version": "test-alternate"}
    alternate = replace(
        original,
        configuration=config,
        identity_sha256=segment_identity(
            success.source_sha256.hex(), success.parser_version, config
        ),
    )
    assert await persist(replace(success, segment_snapshot=alternate))
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(SegmentResult)) == 2
        assert await session.scalar(select(func.count()).select_from(SegmentWindow)) == 2 * len(
            original.windows
        )
        assert await session.scalar(select(func.count()).select_from(SegmentCandidate)) == 2 * len(
            original.candidates
        )


async def test_skill_ranking_and_history(
    migrated_engine: AsyncEngine, database_settings: Settings, reference: Path
) -> None:
    app = create_app(database_settings.model_copy(update={"segment_reference_dll": reference}))
    data = input_map()
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)
    legacy = prepare_analysis(data, True, reference, True)
    assert isinstance(legacy, PreparedAnalysis) and legacy.segment_snapshot
    async with sessions() as session, session.begin():
        await save_analysis(session, legacy)
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            url = "/lab/api/skills/search"
            assert (await client.get(url, params={"skill": "jump"})).json()["covered_maps"] == 0
            ids = []
            for title in ("a", "b"):
                response = await client.post("/analyses", content=data + b"\n//" + title.encode())
                assert response.status_code == 201
                ids.append(response.json()["id"])
            original = await client.post("/analyses", content=data)
            ids.append(original.json()["id"])
            params = {"skill": "jump", "limit": "1"}
            page = (await client.get(url, params=params)).json()
            assert page["covered_maps"] == 3
            found = []
            while True:
                [hit] = page["rows"]
                found.append(hit["row"]["analysis_id"])
                assert hit["coverage"] > 0 and hit["score"] > 0
                t = (
                    await client.get(
                        f"/lab/api/analyses/{found[-1]}/segments",
                        params={"identity_sha256": hit["identity_sha256"]},
                    )
                ).json()
                assert hit["evidence"] in t["candidates"]
                if not page["next_cursor"]:
                    break
                page = (
                    await client.get(url, params={**params, "cursor": page["next_cursor"]})
                ).json()
            assert found == sorted(ids)
            assert (await client.get(url, params={"skill": "reading"})).status_code == 422
            assert (await client.get(url, params={"skill": "stream"})).json()["rows"]
            old = (
                await client.get(
                    f"/lab/api/analyses/{ids[-1]}/segments",
                    params={"identity_sha256": legacy.segment_snapshot.identity_sha256},
                )
            ).json()
            assert old["configuration"]["pattern_version"].endswith("/2")
