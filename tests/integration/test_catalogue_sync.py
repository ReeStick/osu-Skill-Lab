import asyncio
import bz2
import hashlib
import io
import tarfile
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import cast
from unittest.mock import patch

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.application.service import AnalysisService
from osu_skill_lab.infrastructure import analysis_repository, ppy_archive
from osu_skill_lab.infrastructure.catalogue_sync import align_pipeline, enqueue_new, seed_candidates
from osu_skill_lab.infrastructure.database import Database
from osu_skill_lab.infrastructure.hinamizawa import HinamizawaClient
from osu_skill_lab.infrastructure.job_models import AnalysisJob, CatalogueSync
from osu_skill_lab.infrastructure.models import BeatmapSource, TagPrediction
from osu_skill_lab.workers.catalogue_sync import discover, seed
from tests.integration.test_segments import input_map

pytestmark = pytest.mark.integration


async def test_archive_then_daily(
    migrated_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = Database.__new__(Database)
    db.session_factory = async_sessionmaker(migrated_engine, expire_on_commit=False)
    raw = input_map()
    raw = raw.replace(b"[Difficulty]", b"[Metadata]\nBeatmapID:123\nBeatmapSetID:456\n[Difficulty]")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for mid, data in [(123, raw), (124, raw), (125, b"invalid")]:
            item = tarfile.TarInfo(f"{ppy_archive.NAME}/{mid}.osu")
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    archive = bz2.compress(buf.getvalue())
    monkeypatch.setattr(ppy_archive, "SIZE", len(archive))
    monkeypatch.setattr(ppy_archive, "DIGEST", hashlib.sha256(archive).digest())
    async with db.session() as s, s.begin():
        s.add(CatalogueSync(id=1, archive=ppy_archive.NAME))
    with pytest.raises(ValueError):
        await seed(db, io.BytesIO(archive[:-1]), 1)
    await seed(db, io.BytesIO(archive), 1)
    await seed(db, io.BytesIO(archive), 1)
    async with db.session() as s, s.begin():
        state = await s.get(CatalogueSync, 1)
        assert state and state.completed_at and (state.imported, state.skipped) == (1, 2)
        assert await s.scalar(select(func.count()).select_from(TagPrediction)) == 1
        assert await s.scalar(select(BeatmapSource.provider)) == "data.ppy.sh"
        assert await enqueue_new(s, [123]) == 0

    class Api:
        async def ranked_page(self, page: int) -> dict[str, object]:
            return {
                "page": page,
                "total_pages": 2,
                "beatmapsets": [
                    {
                        "ranked_date": "2026-12-05T00:00:00Z",
                        "beatmaps": [
                            {"id": i, "mode_int": mode, "status": "ranked"}
                            for i, mode in [(123, 0), (126, 0), (127, 1)]
                        ],
                    }
                ],
            }

    for _ in range(2):
        assert await discover(db, cast(HinamizawaClient, Api()), ppy_archive.DATE) == datetime(
            2026, 12, 5, tzinfo=UTC
        )
    async with db.session() as s:
        rows = (
            await s.execute(
                select(AnalysisJob.beatmap_id, AnalysisJob.status).order_by(AnalysisJob.id)
            )
        ).all()
        assert [(mid, status) for mid, status in rows] == [(123, "succeeded"), (126, "queued")]


async def test_sha_reuse_before_cpu_and_pipeline_change(
    migrated_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = Database.__new__(Database)
    db.session_factory = async_sessionmaker(migrated_engine, expire_on_commit=False)
    raw = input_map().replace(
        b"[Difficulty]", b"[Metadata]\nBeatmapID:123\nBeatmapSetID:456\n[Difficulty]"
    )

    async def stream() -> AsyncIterator[bytes]:
        yield raw

    with ThreadPoolExecutor(2) as pool, patch.object(pool, "submit", wraps=pool.submit) as submit:
        services = [AnalysisService(db, pool) for _ in range(2)]
        results = await asyncio.gather(*(svc.analyze_stream(stream()) for svc in services))
        assert results[0].record.id == results[1].record.id
        assert submit.call_count == 1
        async with db.session() as s:
            ids, reused = await seed_candidates(s, {123: raw})
            assert not ids and 123 in reused
        await AnalysisService(db, pool).analyze_stream(stream(), include_difficulty=False)
        assert submit.call_count == 1
        monkeypatch.setattr(analysis_repository, "MODEL_ID", "0" * 64)
        async with db.session() as s:
            assert await seed_candidates(s, {123: raw}) == ([123], {})
        monkeypatch.setattr("osu_skill_lab.analysis.classifier.MODEL_ID", "0" * 64)
        updated = await services[0].analyze_stream(stream())
        assert updated.created
        assert not (await services[1].analyze_stream(stream())).created
        assert submit.call_count == 2
        async with db.session() as s:
            assert await s.scalar(select(func.count()).select_from(TagPrediction)) == 2


def test_checkpoint_only_rewinds_for_new_pipeline() -> None:
    checkpoint = CatalogueSync(id=1, archive=ppy_archive.NAME)
    align_pipeline(checkpoint)
    checkpoint.imported = 10
    checkpoint.completed_at = ppy_archive.DATE
    align_pipeline(checkpoint)
    assert checkpoint.imported == 10
    checkpoint.pipeline = "previous"
    align_pipeline(checkpoint)
    assert checkpoint.imported == 0 and checkpoint.completed_at is None
