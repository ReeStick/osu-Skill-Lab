"""Bootstrap once from data.ppy.sh, then discover newly ranked maps every day."""

import asyncio
import logging
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import islice
from typing import BinaryIO

import httpx
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import text, update
from sqlalchemy.exc import SQLAlchemyError

from osu_skill_lab.application.batches import BatchCapacityError
from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.application.service import AnalysisUnavailableError
from osu_skill_lab.application.sources import MirrorError
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure import ppy_archive
from osu_skill_lab.infrastructure.catalogue_sync import (
    align_pipeline,
    commit_seed,
    enqueue_new,
    seed_candidates,
)
from osu_skill_lab.infrastructure.database import Database
from osu_skill_lab.infrastructure.hinamizawa import HinamizawaClient
from osu_skill_lab.infrastructure.job_models import CatalogueSync
from osu_skill_lab.infrastructure.processing_control import wait_until_running
from osu_skill_lab.infrastructure.provider_budget import PostgresMirrorBudget

log = logging.getLogger(__name__)


class Difficulty(BaseModel):
    id: int = Field(gt=0, le=10**12)
    mode_int: int
    status: str


class MapSet(BaseModel):
    ranked_date: AwareDatetime
    beatmaps: list[Difficulty]


class RankedPage(BaseModel):
    page: int
    total_pages: int = Field(ge=1)
    beatmapsets: list[MapSet] = Field(min_length=1, max_length=100)


async def discover(db: Database, api: HinamizawaClient, since: datetime) -> datetime:
    # Overlap late indexing. Never advance on a partial or malformed response.
    cutoff = since - timedelta(days=7)
    high = since
    page = 1
    visited = set()
    while True:
        await wait_until_running(db)
        response = RankedPage.model_validate(await api.ranked_page(page))
        if response.page != page:
            raise ValueError("Unexpected search page")
        ids = []
        for group in response.beatmapsets:
            high = max(high, group.ranked_date)
            if group.ranked_date < cutoff:
                continue
            for item in group.beatmaps:
                if (
                    item.mode_int == 0
                    and item.status in {"ranked", "approved"}
                    and item.id not in visited
                ):
                    visited.add(item.id)
                    ids.append(item.id)
        for start in range(0, len(ids), 100):
            while True:
                await wait_until_running(db)
                try:
                    async with db.session() as session, session.begin():
                        count = await enqueue_new(session, ids[start : start + 100])
                    log.info("Ranked page %s: queued %s", page, count)
                    break
                except BatchCapacityError:
                    await asyncio.sleep(30)
        if page >= response.total_pages or all(
            g.ranked_date < cutoff for g in response.beatmapsets
        ):
            return high
        page += 1


async def seed(db: Database, stream: BinaryIO, parallelism: int) -> None:
    await asyncio.to_thread(ppy_archive.verify, stream)
    async with db.session() as session, session.begin():
        state = await session.get(CatalogueSync, 1)
        if (
            not state
            or state.archive != ppy_archive.NAME
            or state.archive_sha256 not in (None, ppy_archive.DIGEST)
        ):
            raise ValueError("Different snapshot in progress")
        align_pipeline(state)
        if state.completed_at:
            return
        state.archive_sha256 = ppy_archive.DIGEST
        offset = state.imported + state.skipped
    entries = ppy_archive.members(stream, offset)
    loop = asyncio.get_running_loop()
    with ProcessPoolExecutor(max_workers=parallelism) as pool:
        while chunk := await asyncio.to_thread(list, islice(entries, 64)):
            await wait_until_running(db)
            raw = {mid: b for mid, b in chunk if b"file format v14" in b[:40]}
            async with db.session() as session:
                ids, valid = await seed_candidates(session, raw)
            results = await asyncio.gather(
                *(loop.run_in_executor(pool, prepare_analysis, raw[i], True) for i in ids)
            )
            valid.update(
                {
                    mid: c
                    for mid, c in zip(ids, results, strict=True)
                    if isinstance(c, PreparedAnalysis)
                    and c.metadata.beatmap_id in (None, mid)
                    and c.metadata.beatmap_set_id
                }
            )
            while True:
                try:
                    async with db.session() as session, session.begin():
                        added = await commit_seed(session, offset, len(chunk), valid)
                    break
                except BatchCapacityError:
                    await asyncio.sleep(30)
            offset += len(chunk)
            if offset % 1024 == 0 or offset <= 256:
                log.info("Archive processed %s, last batch imported %s", offset, added)
    async with db.session() as session, session.begin():
        await session.execute(
            update(CatalogueSync)
            .where(CatalogueSync.id == 1)
            .values(completed_at=datetime.now(UTC), ranked_cursor=ppy_archive.DATE)
        )
    log.info("Archive complete: %s entries", offset)


async def run(settings: Settings) -> None:
    db = Database(settings)
    api = HinamizawaClient(budget=PostgresMirrorBudget(db))
    try:
        # Dedicated session lock, released even after an interrupted process.
        async with db.engine.connect() as conn:
            while not await conn.scalar(text("select pg_try_advisory_lock(73519242)")):
                await conn.commit()
                await asyncio.sleep(60)
            await conn.commit()
            async with db.session() as session, session.begin():
                checkpoint = await session.get(CatalogueSync, 1, with_for_update=True)
                if checkpoint is None:
                    checkpoint = CatalogueSync(id=1, archive=ppy_archive.NAME)
                    session.add(checkpoint)
                align_pipeline(checkpoint)
            while True:
                try:
                    await wait_until_running(db)
                    async with db.session() as session:
                        state = await session.get(CatalogueSync, 1)
                        assert state
                        done = state.completed_at
                        checked = state.checked_at
                        cursor = state.ranked_cursor
                        issue = state.issue
                    if issue and "forbidden" in issue:
                        log.error("Access denied: %s. Paused until operator clears issue", issue)
                        await asyncio.sleep(10)
                        continue
                    if not done:
                        # Keep the verified bytes through short DB outages rather than
                        # re-downloading the whole snapshot for a transient timeout.
                        with await asyncio.to_thread(ppy_archive.download) as data:
                            while True:
                                try:
                                    data.seek(0)
                                    await seed(db, data, settings.worker_concurrency)
                                    break
                                except (SQLAlchemyError, TimeoutError) as exc:
                                    log.warning("Archive checkpoint retry: %s", type(exc).__name__)
                                    await asyncio.sleep(30)
                        continue
                    now = datetime.now(UTC)
                    if checked and now < checked + timedelta(days=1):
                        await asyncio.sleep(
                            min(10, (checked + timedelta(days=1) - now).total_seconds())
                        )
                        continue
                    high = await discover(db, api, cursor or ppy_archive.DATE)
                    async with db.session() as session, session.begin():
                        await session.execute(
                            update(CatalogueSync)
                            .where(CatalogueSync.id == 1)
                            .values(ranked_cursor=high, checked_at=datetime.now(UTC))
                        )
                except MirrorError as exc:
                    if "forbidden" in exc.code:
                        async with db.session() as session, session.begin():
                            await session.execute(
                                update(CatalogueSync)
                                .where(CatalogueSync.id == 1)
                                .values(issue=exc.code)
                            )
                    log.warning("Source error: %s", exc.code)
                    await asyncio.sleep(exc.retry_after or 60)
                except (
                    httpx.HTTPError,
                    SQLAlchemyError,
                    AnalysisUnavailableError,
                    OSError,
                    ValueError,
                ) as exc:
                    log.warning("Sync waiting: %s", type(exc).__name__)
                    await asyncio.sleep(60)
    finally:
        await api.close()
        await db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(run(Settings()))
