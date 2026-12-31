import asyncio
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.analysis import map_skills
from osu_skill_lab.application.osu_metadata import OsuMetadata
from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.application.segment_preparation import segment_configuration, segment_identity
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult
from osu_skill_lab.infrastructure.osu_repository import save_match
from osu_skill_lab.infrastructure.segment_models import (
    SegmentCandidate,
    SegmentResult,
    SegmentWindow,
)
from osu_skill_lab.infrastructure.segment_repository import reclassify_batch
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
            assert all(p["note_count"] >= 5 for p in report["candidates"])
            card = (await client.get(f"/lab/api/analyses/{analysis_id}")).json()
            assert card["current_identity"] == report["identity_sha256"]
            assert any(s["skill"] == "jump" for s in card["versions"][0]["skills"])
            assert (await client.get("/lab/api/catalogue")).json()["rows"] == []
            now = datetime.now(UTC)
            async with sessions() as session, session.begin():
                await save_match(
                    session,
                    result["beatmap"]["input_id"],
                    OsuMetadata(
                        123,
                        456,
                        result["beatmap"]["md5"],
                        "Verified",
                        "Artist",
                        "Mapper",
                        7,
                        "Difficulty",
                        "ranked",
                        now,
                        now,
                    ),
                )
            low = (
                await client.get("/lab/api/catalogue", params={"scope": "primary", "group": "set"})
            ).json()
            assert low["set_leaders"] == {"456": []} and low["rows"][0]["weighted_tags"] == []
            assert not (await client.get("/lab/api/catalogue?scope=primary&tag=streams")).json()[
                "rows"
            ]
            async with sessions() as session, session.begin():
                await session.execute(update(DifficultyResult).values(star_rating=4))
            page = (
                await client.get(
                    "/lab/api/catalogue",
                    params={
                        "q": "Mapper",
                        "skill": "stream",
                        "min_ar": 0,
                        "max_od": 10,
                    },
                )
            ).json()
            assert page["covered_maps"] == 1
            url = "/lab/api/catalogue"
            lead = (
                await client.get(url, params={"q": "tag=streams stars>=0", "scope": "primary"})
            ).json()
            assert lead["rows"][0]["weighted_tags"][0]["role"] == "primary"
            assert lead["available_tags"] == ["jumps", "streams", "bursts"]
            for scope, n in [("primary", 0), ("any", 1)]:
                data_page = (await client.get(url, params={"scope": scope, "tag": "jumps"})).json()
                assert data_page["catalogue_maps"] == len(data_page["rows"]) == n
                overview = (await client.get("/lab/api/styles", params={"scope": scope})).json()
                assert sum(overview["counts"]["jumps"]) == n
                assert sum(overview["counts"]["streams"]) == 1
                excluded = (
                    await client.get(url, params={"scope": scope, "q": "-tag=jumps"})
                ).json()
                assert excluded["catalogue_maps"] == 1 - n
            assert page["rows"][0]["analysis_id"] == analysis_id
            assert page["rows"][0]["sr"] is not None
            assert {s["skill"] for s in page["rows"][0]["tags"]} == {"stream"}
            assert all(
                s["is_main"] and s["difficulty_share"] >= 0.1 for s in page["rows"][0]["tags"]
            )
            assert all(p["difficulty_share"] is not None for p in report["candidates"])
            assert (await client.get("/lab/api/catalogue", params={"skill": "jump"})).json()[
                "rows"
            ] == []
            assert (
                await client.get(
                    "/lab/api/catalogue",
                    params={
                        "skill": "jump",
                        "min_sr": 100,
                    },
                )
            ).json()["rows"] == []
            assert (
                await client.get(
                    "/lab/api/catalogue",
                    params={
                        "skill": "jump",
                        "min_ar": 10,
                        "max_ar": 1,
                    },
                )
            ).status_code == 422
            legacy = prepare_analysis(data, True, reference, True)
            assert isinstance(legacy, PreparedAnalysis)
            async with sessions() as session, session.begin():
                await save_analysis(session, legacy)
            card = (await client.get(f"/lab/api/analyses/{analysis_id}")).json()
            assert len(card["versions"]) == 2
            assert any(
                "classification_version" not in v["snapshot"]["configuration"]
                for v in card["versions"]
            )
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


async def test_reclassify_stored_measurements_preserves_history(
    migrated_engine: AsyncEngine, database_settings: Settings, reference: Path
) -> None:
    prepared = prepare_analysis(input_map(), True, reference)
    assert isinstance(prepared, PreparedAnalysis)
    snapshot = prepared.segment_snapshot
    assert snapshot is not None and snapshot.status == "complete"
    old_config = segment_configuration(classification_version=map_skills.LEGACY_VERSION)
    note_config = segment_configuration(classification_version=map_skills.NOTE_VERSION)
    note_identity = segment_identity(
        prepared.source_sha256.hex(), prepared.parser_version, note_config
    )
    old = replace(
        snapshot,
        configuration=old_config,
        identity_sha256=segment_identity(
            prepared.source_sha256.hex(), prepared.parser_version, old_config
        ),
        candidates=tuple(
            replace(p, difficulty_share=None, axis_deviation_deg=None) for p in snapshot.candidates
        ),
        difficulty_shares=(),
    )
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        record = (await save_analysis(session, replace(prepared, segment_snapshot=old))).record
        now = datetime.now(UTC)
        await save_match(
            session,
            record.beatmap.input_id,
            OsuMetadata(
                123,
                456,
                record.beatmap.md5,
                "Verified",
                "Artist",
                "Mapper",
                7,
                "Difficulty",
                "ranked",
                now,
                now,
            ),
        )
    async with sessions() as session, session.begin():
        _, created = await reclassify_batch(session)
        assert created == 1
    async with sessions() as session, session.begin():
        assert (await reclassify_batch(session))[1] == 0
        assert await session.scalar(select(func.count()).select_from(SegmentResult)) == 2
        assert await session.scalar(select(func.count()).select_from(SegmentWindow)) == 2 * len(
            snapshot.windows
        )
        assert await session.scalar(select(func.count()).select_from(SegmentCandidate)) == 2 * len(
            snapshot.candidates
        )

    def replay_tag_migration(connection: Connection) -> None:
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.attributes["connection"] = connection
        command.downgrade(config, "0011_map_skill_coverage")
        command.upgrade(config, "head")

    async with migrated_engine.begin() as connection:
        await connection.run_sync(replay_tag_migration)
    async with sessions() as session, session.begin():
        await save_analysis(session, prepared)
        await session.execute(update(DifficultyResult).values(star_rating=4))
    app = create_app(database_settings.model_copy(update={"segment_reference_dll": reference}))
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            card = (await client.get(f"/lab/api/analyses/{record.id}")).json()
            assert card["current_identity"] == snapshot.identity_sha256
            versions = {v["snapshot"]["identity_sha256"]: v for v in card["versions"]}
            before = {s["skill"]: s for s in versions[old.identity_sha256]["skills"]}
            after = {s["skill"]: s for s in versions[note_identity]["skills"]}
            weighted = {s["skill"]: s for s in versions[snapshot.identity_sha256]["skills"]}
            assert before["jump"]["is_main"] and not after["jump"]["is_main"]
            assert before["stream"]["is_main"] and after["stream"]["is_main"]
            assert {key: s["covered_notes"] for key, s in before.items()} == {
                key: s["covered_notes"] for key, s in after.items()
            }
            assert all(s["difficulty_share"] is None for s in after.values())
            assert weighted["stream"]["difficulty_share"] > weighted["jump"]["difficulty_share"]
            assert weighted["stream"]["is_main"] and not weighted["jump"]["is_main"]
            assert (await client.get("/lab/api/catalogue", params={"skill": "jump"})).json()[
                "rows"
            ] == []
            assert (
                len(
                    (await client.get("/lab/api/catalogue", params={"skill": "stream"})).json()[
                        "rows"
                    ]
                )
                == 1
            )


async def test_set_leaders_ignore_search_and_paging(
    migrated_engine: AsyncEngine, reference: Path
) -> None:
    from osu_skill_lab.application.catalogue import CatalogueFilters
    from osu_skill_lab.infrastructure.catalogue_repository import catalogue
    from osu_skill_lab.infrastructure.segment_models import MapSkillCoverage

    now = datetime.now(UTC)
    async with async_sessionmaker(migrated_engine)() as session, session.begin():
        for mid, sid, stars in [(1, 101, 5.0), (2, 101, 6.0), (3, 102, 6.0), (4, 103, 7.0)]:
            data = input_map() + b"\n" * mid
            prepared = prepare_analysis(data, True, reference)
            assert isinstance(prepared, PreparedAnalysis)
            record = (await save_analysis(session, prepared)).record
            key = record.beatmap.input_id
            await save_match(
                session,
                key,
                OsuMetadata(
                    mid,
                    sid,
                    record.beatmap.md5,
                    "Song",
                    "A",
                    "B",
                    7,
                    f"Diff{mid}",
                    "ranked",
                    now,
                    now,
                ),
            )
            await session.execute(
                update(DifficultyResult)
                .where(DifficultyResult.input_id == key)
                .values(star_rating=stars)
            )
            if mid == 1:
                snapshot = await session.scalar(
                    select(SegmentResult.id).where(SegmentResult.input_id == key)
                )
                await session.execute(
                    update(MapSkillCoverage)
                    .where(MapSkillCoverage.snapshot_id == snapshot)
                    .values(is_main=MapSkillCoverage.skill == "jump")
                )
        found = await catalogue(session, CatalogueFilters(group="set", q="Diff2 stars>=6"))
        assert len(found.rows) == 1 and found.set_leaders == {101: ["jumps", "streams"]}
        assert found.rows[0].beatmap_id == 2
        for order in ["stars_desc", "stars_asc", "recent"]:
            cursor = None
            seen: list[int | None] = []
            while True:
                result = await catalogue(
                    session,
                    CatalogueFilters.model_validate(
                        dict(group="set", sort=order, limit=1, cursor=cursor)
                    ),
                )
                assert result.catalogue_sets == 3 and result.catalogue_maps == 4
                sets = {r.beatmap_set_id for r in result.rows}
                assert len(sets) == 1 and not sets.intersection(seen)
                seen.extend(sets)
                if sets == {101}:
                    assert len(result.rows) == 2
                cursor = result.next_cursor
                if not cursor:
                    break
            assert len(seen) == 3
