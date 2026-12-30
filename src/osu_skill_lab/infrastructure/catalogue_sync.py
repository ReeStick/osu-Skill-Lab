"""Transactional archive ingestion and reconciliation with queued imports."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.application.batches import TERMINAL, BatchItemRequest, BatchRequest
from osu_skill_lab.application.preparation import PreparedAnalysis, full_pipeline_identity
from osu_skill_lab.application.sources import SourceReceipt
from osu_skill_lab.infrastructure import (
    analysis_repository,
    job_repository,
    ppy_archive,
    source_repository,
)
from osu_skill_lab.infrastructure.job_models import AnalysisBatch, AnalysisJob, CatalogueSync
from osu_skill_lab.infrastructure.models import (
    BeatmapInput,
    BeatmapSource,
    OsuBeatmapMatch,
)


def align_pipeline(state: CatalogueSync) -> None:
    algorithm, parser, config = full_pipeline_identity()
    identity = f"{algorithm}:{parser}:{config.hex()}"
    if state.pipeline != identity:
        state.pipeline = identity
        state.imported = state.skipped = 0
        state.completed_at = state.checked_at = state.ranked_cursor = None


async def missing(session: AsyncSession, ids: list[int]) -> list[int]:
    """Only public provenance counts, never trust IDs from user uploads."""
    _, parser, _ = full_pipeline_identity()
    known = set(
        await session.scalars(
            select(AnalysisJob.beatmap_id)
            .join(AnalysisBatch, AnalysisBatch.id == AnalysisJob.batch_id)
            .where(
                AnalysisJob.beatmap_id.in_(ids),
                AnalysisJob.status.not_in(TERMINAL)
                | (
                    (AnalysisJob.error_code == "unsupported_version")
                    & (AnalysisBatch.parser_version == parser)
                ),
            )
        )
    )
    for key, source in (
        (OsuBeatmapMatch.beatmap_id, OsuBeatmapMatch),
        (BeatmapSource.requested_beatmap_id, BeatmapSource),
    ):
        query = (
            analysis_repository.current_results()
            .join(source, source.input_id == BeatmapInput.id)
            .with_only_columns(key)
            .where(key.in_(ids))
        )
        known.update(await session.scalars(query))
    return [i for i in dict.fromkeys(ids) if i not in known]


@dataclass(frozen=True)
class CachedSeed:
    input_id: int
    result_id: int
    source_sha256: bytes
    source_md5: bytes
    set_id: int


async def seed_candidates(
    session: AsyncSession, raw: dict[int, bytes]
) -> tuple[list[int], dict[int, CachedSeed | PreparedAnalysis]]:
    # Attach provenance to identical private uploads without running the CPU again.
    digests = {mid: hashlib.sha256(data).digest() for mid, data in raw.items()}
    query = analysis_repository.current_results().where(
        BeatmapInput.source_sha256.in_(list(digests.values()))
    )
    cached = {m.source_sha256: (rid, m) for rid, m in await session.execute(query)}
    public = set(
        await session.scalars(
            select(BeatmapSource.input_id).where(BeatmapSource.requested_beatmap_id.in_(list(raw)))
        )
    )
    ids = []
    reused: dict[int, CachedSeed | PreparedAnalysis] = {}
    for mid, digest in digests.items():
        if digest not in cached:
            ids.append(mid)
            continue
        rid, m = cached[digest]
        if m.id not in public and m.claimed_beatmap_id in (None, mid) and m.claimed_beatmap_set_id:
            reused[mid] = CachedSeed(m.id, rid, digest, m.source_md5, m.claimed_beatmap_set_id)
    return ids, reused


async def enqueue_new(session: AsyncSession, ids: list[int]) -> int:
    # Same lock as submission, so the active-job check and acceptance are atomic.
    await session.execute(text("SELECT pg_advisory_xact_lock(73519241)"))
    new = await missing(session, ids)
    if new:
        request = BatchRequest(items=[BatchItemRequest(beatmap_id=i) for i in new])
        await job_repository.submit(session, request, uuid4())
    return len(new)


async def commit_seed(
    session: AsyncSession, offset: int, size: int, valid: dict[int, PreparedAnalysis | CachedSeed]
) -> int:
    """Finish the queue batch in the same transaction. No raw bytes in the outbox."""
    state = await session.get(CatalogueSync, 1, with_for_update=True)
    if state is None or state.imported + state.skipped != offset or state.completed_at:
        raise RuntimeError("Archive checkpoint changed")
    if valid:
        # Never publish a second version over an existing public ID during bootstrap.
        for key, source in (
            (OsuBeatmapMatch.beatmap_id, OsuBeatmapMatch),
            (BeatmapSource.requested_beatmap_id, BeatmapSource),
        ):
            for mid, digest in await session.execute(
                select(key, BeatmapInput.source_sha256)
                .join(BeatmapInput, BeatmapInput.id == source.input_id)
                .where(key.in_(list(valid)))
            ):
                if mid in valid and valid[mid].source_sha256 != digest:
                    valid.pop(mid)
    if valid:
        request = BatchRequest(
            items=[
                BatchItemRequest(beatmap_id=i, expected_sha256=c.source_sha256.hex())
                for i, c in valid.items()
            ]
        )
        batch = await job_repository.submit(session, request, uuid4(), archive=True)
        now = datetime.now(UTC)
        for job in batch.items:
            c = valid[job.beatmap_id]
            if isinstance(c, CachedSeed):
                input_id, result_id, sid = c.input_id, c.result_id, c.set_id
            else:
                assert c.metadata.beatmap_set_id
                sid = c.metadata.beatmap_set_id
                input_id, result_id, _ = await analysis_repository.persist_analysis(session, c)
            await source_repository.save_source(
                session,
                input_id,
                SourceReceipt(
                    job.beatmap_id,
                    sid,
                    c.source_sha256,
                    c.source_md5,
                    ppy_archive.DATE,
                    now,
                    now,
                    metadata_source_layer="file_claim",
                    file_source_layer=ppy_archive.NAME,
                    provider="data.ppy.sh",
                    adapter_version="ppy-archive/1",
                    metadata_schema_version="osu-v14/1",
                ),
            )
            await session.execute(
                update(AnalysisJob)
                .where(AnalysisJob.id == job.id)
                .values(
                    status="succeeded",
                    analysis_id=result_id,
                    attempts=1,
                    observed_sha256=c.source_sha256,
                )
            )
    state.imported += len(valid)
    state.skipped += size - len(valid)
    return len(valid)
