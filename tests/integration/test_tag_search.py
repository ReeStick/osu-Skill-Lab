from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.application.osu_metadata import OsuMetadata
from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.application.skill_profile import trial_model_id
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult
from osu_skill_lab.infrastructure.models import TagPrediction
from osu_skill_lab.infrastructure.osu_repository import save_match
from osu_skill_lab.infrastructure.trial_repository import save_trial
from osu_skill_lab.main import create_app
from tests.integration.test_segments import input_map

pytestmark = pytest.mark.integration


async def test_classified_catalogue(
    migrated_engine: AsyncEngine, database_settings: Settings
) -> None:
    candidate = prepare_analysis(input_map(), True)
    assert isinstance(candidate, PreparedAnalysis)
    assert candidate.prediction and candidate.prediction.scores
    tag = candidate.prediction.scores[0][0]
    now = datetime.now(UTC)
    async with async_sessionmaker(migrated_engine)() as session, session.begin():
        saved = await save_analysis(session, candidate)
        assert not (await save_analysis(session, candidate)).created
        await save_match(
            session,
            saved.record.beatmap.input_id,
            OsuMetadata(
                123,
                456,
                candidate.source_md5.hex(),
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
    app = create_app(database_settings)
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            url = "/lab/api/catalogue"
            status = (await client.get("/lab/api/sync")).json()
            assert status["issue"] is None
            newest = (await client.get(url, params={"newest": "true"})).json()
            assert newest["rows"][0]["analysis_id"] == saved.record.id
            assert newest["rows"][0]["weighted_tags"] is None
            missing = await client.get(url, params={"scope": "any", "tag": "-jumps"})
            assert missing.json()["catalogue_maps"] == 0
            assert newest["rows"][0]["sr"] < 4 and newest["rows"][0]["predictions"] == []
            assert not (await client.get(url, params={"tag": tag})).json()["rows"]
            async with async_sessionmaker(migrated_engine)() as session, session.begin():
                await session.execute(update(DifficultyResult).values(star_rating=4.0))
            response = await client.get(
                url, params={"q": "Mapper Artist stars>=0 ar<=10", "tag": tag}
            )
            page = response.json()
            assert page["classified_maps"] == 1, page
            assert len(page["available_tags"]) == 58
            assert tag in page["rows"][0]["predictions"]
            row = page["rows"][0]
            assert row["beatmap_set_id"] == 456
            overview = (await client.get("/lab/api/styles")).json()
            assert overview["rated_maps"] == 1
            assert len(overview["counts"]) == 58
            bucket = min(10, int(row["sr"]))
            assert overview["counts"][tag][bucket] == 1
            for name, cells in overview["counts"].items():
                assert sum(cells) <= 1
                if cells[bucket]:
                    q = f"stars>={bucket}" + (f" stars<{bucket + 1}" if bucket < 10 else "")
                    match = await client.get(url, params={"q": q, "tag": name})
                    assert match.json()["catalogue_maps"] == 1
            conflict = await client.get(url, params=[("tag", tag), ("tag", "-" + tag)])
            assert conflict.json()["rows"] == []
            card = await client.get(f"/lab/api/analyses/{saved.record.id}")
            assert card.json()["predictions"] == page["rows"][0]["predictions"]
            for params in (
                {"tag": "-" + tag},
                {"q": "stars>100"},
                {"q": "ar<0"},
                {"q": "od!=8 od=8"},
            ):
                assert (await client.get(url, params=params)).json()["rows"] == []
            assert (await client.get(url, params={"q": "stars>="})).status_code == 422
            assert (await client.get(url, params={"tag": "unknown"})).status_code == 422

            # Controlled SR boundaries and two matching subtypes on the same difficulty.
            for sr, level in [(6.999, 6), (7.0, 7), (11.2, 10)]:
                async with async_sessionmaker(migrated_engine)() as session, session.begin():
                    await session.execute(
                        update(DifficultyResult)
                        .where(DifficultyResult.input_id == saved.record.beatmap.input_id)
                        .values(star_rating=sr)
                    )
                    await session.execute(
                        update(TagPrediction)
                        .where(TagPrediction.analysis_id == saved.record.id)
                        .values(tags=["large jumps", "short jumps"], scores=[0.6, 0.7])
                    )
                summary = (await client.get("/lab/api/styles")).json()
                assert summary["counts"]["jumps"][level] == 1
                assert sum(summary["counts"]["jumps"]) == 1
                params = {"q": "stars>=6 stars<7", "tag": "jumps"}
                found = (await client.get(url, params=params)).json()
                assert found["catalogue_maps"] == int(level == 6)

            async with async_sessionmaker(migrated_engine)() as session, session.begin():
                await session.execute(update(DifficultyResult).values(star_rating=3.999))
                await session.execute(
                    update(TagPrediction).values(tags=["jumps", "slider tech"], scores=[0.6, 0.5])
                )
            for expected, query in [(0, "jumps"), (1, "slider tech"), (1, "-jumps")]:
                results = (await client.get(url, params={"tag": query, "group": "set"})).json()
                assert results["catalogue_sets"] == results["catalogue_maps"] == expected
            assert results["rows"][0]["predictions"] == ["slider tech"]
            card = (await client.get(f"/lab/api/analyses/{saved.record.id}")).json()
            assert card["predictions"] == ["slider tech"]
            counts = (await client.get("/lab/api/styles")).json()["counts"]
            assert counts["slider tech"][3] == 1 and counts["jumps"][3] == 0


async def test_trial_isolated_from_scoutsu_and_segments(
    migrated_engine: AsyncEngine, database_settings: Settings
) -> None:
    candidate = prepare_analysis(input_map(), True)
    assert isinstance(candidate, PreparedAnalysis)
    now = datetime.now(UTC)
    async with async_sessionmaker(migrated_engine)() as session, session.begin():
        saved = await save_analysis(session, candidate)
        await save_match(
            session,
            saved.record.beatmap.input_id,
            OsuMetadata(
                123,
                456,
                candidate.source_md5.hex(),
                "Test",
                "Artist",
                "Mapper",
                7,
                "Diff",
                "ranked",
                now,
                now,
            ),
        )
        report = {
            candidate.source_sha256.hex(): {
                "consistency": 0.84,
                "anti aim": 0.38,
                "reading": 0.68,
                "sliders": 0.45,
                "jumps": 0.03,
            }
        }
        eligible = {candidate.source_sha256.hex(): {"anti aim", "consistency"}}
        assert await save_trial(session, trial_model_id(), report, eligible) == 1
        assert await save_trial(session, trial_model_id(), report, eligible) == 0
    app = create_app(database_settings)
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            url = "/lab/api/catalogue"
            params = {"scope": "trial", "group": "set"}
            low = (await client.get(url, params=params)).json()
            assert [v["tag"] for v in low["rows"][0]["weighted_tags"]] == ["reading", "sliders"]
            assert (await client.get(url, params={**params, "tag": "consistency"})).json()[
                "catalogue_maps"
            ] == 0
            async with async_sessionmaker(migrated_engine)() as session, session.begin():
                await session.execute(update(DifficultyResult).values(star_rating=5.1))
            page = (
                await client.get(url, params={**params, "q": 'stars>=5 tag="anti aim" -tag=tech'})
            ).json()
            assert page["set_leaders"] == {"456": ["anti aim", "consistency"]}
            assert page["catalogue_maps"] == page["covered_maps"] == 1
            assert len(page["available_tags"]) == 13
            row = page["rows"][0]
            assert row["predictions"] is None
            assert [t["role"] for t in row["weighted_tags"]] == [
                "primary",
                "primary",
                "secondary",
                "secondary",
            ]
            detail = (await client.get(f"/lab/api/analyses/{saved.record.id}?scope=trial")).json()
            assert row["weighted_tags"] == detail["weighted_tags"]
            assert (await client.get(url, params={"scope": "primary"})).json()[
                "catalogue_maps"
            ] == 0
            assert len((await client.get(url)).json()["available_tags"]) == 58
            assert (await client.get(url, params={**params, "tag": "flow aim"})).status_code == 422
            counts = (await client.get("/lab/api/styles?scope=trial")).json()["counts"]
            assert counts["consistency"][5] == counts["reading"][5] == 1
            assert sum(counts["jumps"]) == 0
