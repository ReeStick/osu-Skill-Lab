from dataclasses import asdict, fields, replace
from datetime import UTC, datetime
from time import perf_counter
from typing import Literal, cast

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from osu_skill_lab.analysis import map_skills
from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata, SegmentSnapshot, WindowValues
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.analysis.skill_difficulty import SkillDifficulty
from osu_skill_lab.application.preparation import pipeline_identity
from osu_skill_lab.application.segment_preparation import segment_configuration, segment_identity
from osu_skill_lab.infrastructure.models import AnalysisResult, BeatmapInput
from osu_skill_lab.infrastructure.segment_models import (
    MapSkillCoverage,
    SegmentCandidate,
    SegmentResult,
    SegmentWindow,
)


def metadata(row: SegmentResult) -> SegmentMetadata:
    return SegmentMetadata(
        row.identity_sha256.hex(),
        row.parser_version,
        row.configuration,
        cast(Literal["complete", "failed"], row.status),
        row.error_code,
        row.elapsed_ms,
        row.computed_at,
        row.total_map_objects,
        row.examined_circle_transitions,
        row.eligible_circle_transitions,
        row.examined_slider_transitions,
        row.eligible_slider_transitions,
    )


async def list_snapshots(
    session: AsyncSession, input_ids: list[int]
) -> dict[int, tuple[SegmentMetadata, ...]]:
    if not input_ids:
        return {}
    rows = await session.scalars(
        select(SegmentResult)
        .where(SegmentResult.input_id.in_(input_ids))
        .order_by(SegmentResult.id)
    )
    grouped: dict[int, list[SegmentMetadata]] = {}
    for row in rows:
        grouped.setdefault(row.input_id, []).append(metadata(row))
    return {key: tuple(value) for key, value in grouped.items()}


async def save_snapshot(
    session: AsyncSession, input_id: int, snapshot: SegmentSnapshot, total_notes: int
) -> bool:
    if snapshot.status != "complete" and (
        snapshot.windows or snapshot.candidates or snapshot.difficulty_shares
    ):
        raise ValueError("Failed catalogue snapshots cannot contain rows")
    values = {field.name: getattr(snapshot, field.name) for field in fields(SegmentMetadata)}
    values["identity_sha256"] = bytes.fromhex(snapshot.identity_sha256)
    statement = pg_insert(SegmentResult).values(
        input_id=input_id,
        configuration_sha256=canonical_sha256(snapshot.configuration),
        **values,
    )
    if snapshot.status == "complete":
        statement = statement.on_conflict_do_update(
            index_elements=[SegmentResult.identity_sha256],
            set_={
                name: getattr(statement.excluded, name)
                for name in values
                if name != "identity_sha256"
            },
            where=SegmentResult.status == "failed",
        )
    else:
        statement = statement.on_conflict_do_nothing(index_elements=[SegmentResult.identity_sha256])
    snapshot_id = await session.scalar(statement.returning(SegmentResult.id))
    if snapshot_id is None:
        return False
    # Each bounded batch uses executemany; children and snapshot commit together.
    if snapshot.windows:
        await session.execute(
            insert(SegmentWindow),
            [
                dict(snapshot_id=snapshot_id, ordinal=i, **asdict(window))
                for i, window in enumerate(snapshot.windows)
            ],
        )
    if snapshot.candidates:
        await session.execute(
            insert(SegmentCandidate),
            [
                dict(snapshot_id=snapshot_id, ordinal=i, **asdict(span))
                for i, span in enumerate(snapshot.candidates)
            ],
        )
    classifier = snapshot.configuration.get("classification_version")
    if classifier in (map_skills.VERSION, map_skills.NOTE_VERSION, map_skills.LEGACY_VERSION):
        measured = map_skills.summarize(snapshot.candidates, total_notes)
        contributions = {s.skill: s for s in snapshot.difficulty_shares}
        if classifier == map_skills.VERSION:
            if {s.skill for s in measured} != set(contributions):
                raise ValueError("Missing or unexpected skill difficulty contribution")
            main = map_skills.select_leaders(
                {key: value.difficulty_share for key, value in contributions.items()},
                map_skills.MIN_PERCENT / 100,
                map_skills.LEADER_GAP_PERCENT / 100,
            )
        elif classifier == map_skills.NOTE_VERSION:
            main = map_skills.main_skills(measured, total_notes)
        else:
            main = {s.skill for s in measured if s.coverage >= map_skills.LEGACY_THRESHOLD}
        coverage = [
            dict(
                snapshot_id=snapshot_id,
                is_main=s.skill in main,
                difficulty_share=contributions[s.skill].difficulty_share
                if s.skill in contributions
                else None,
                aim_share=contributions[s.skill].aim_share if s.skill in contributions else None,
                speed_share=contributions[s.skill].speed_share
                if s.skill in contributions
                else None,
                **asdict(s),
            )
            for s in measured
        ]
        if coverage:
            await session.execute(insert(MapSkillCoverage), coverage)
    return True


def window_values(row: SegmentWindow) -> WindowValues:
    return WindowValues(**{field.name: getattr(row, field.name) for field in fields(WindowValues)})


def candidate_values(row: SegmentCandidate) -> PatternSpan:
    return PatternSpan(**{field.name: getattr(row, field.name) for field in fields(PatternSpan)})


async def current_timeline(
    session: AsyncSession, input_id: int, parser_version: str, identity_sha256: str | None = None
) -> SegmentSnapshot | None:
    row = await session.scalar(
        select(SegmentResult).where(
            SegmentResult.input_id == input_id,
            SegmentResult.parser_version == parser_version,
            SegmentResult.identity_sha256 == bytes.fromhex(identity_sha256)
            if identity_sha256
            else SegmentResult.configuration_sha256 == canonical_sha256(segment_configuration()),
        )
    )
    if row is None:
        return None
    if row.status != "complete":
        return SegmentSnapshot(**asdict(metadata(row)))
    windows = await session.scalars(
        select(SegmentWindow)
        .where(SegmentWindow.snapshot_id == row.id)
        .order_by(SegmentWindow.ordinal)
    )
    candidates = await session.scalars(
        select(SegmentCandidate)
        .where(SegmentCandidate.snapshot_id == row.id)
        .order_by(SegmentCandidate.ordinal)
    )
    coverage = await session.scalars(
        select(MapSkillCoverage)
        .where(
            MapSkillCoverage.snapshot_id == row.id,
            MapSkillCoverage.difficulty_share.is_not(None),
        )
        .order_by(MapSkillCoverage.skill)
    )
    return SegmentSnapshot(
        **asdict(metadata(row)),
        windows=tuple(window_values(w) for w in windows),
        candidates=tuple(candidate_values(c) for c in candidates),
        difficulty_shares=tuple(
            SkillDifficulty(c.skill, c.difficulty_share, c.aim_share, c.speed_share)
            for c in coverage
            if c.difficulty_share is not None
            and c.aim_share is not None
            and c.speed_share is not None
        ),
    )


async def reclassify_batch(
    session: AsyncSession, after_id: int = 0, limit: int = 25
) -> tuple[int, int]:
    """Create new versioned snapshots from compatible, complete stored measurements."""
    algorithm, parser, basic_config = pipeline_identity()
    previous_config = segment_configuration(classification_version=map_skills.LEGACY_VERSION)
    current_config = segment_configuration(classification_version=map_skills.NOTE_VERSION)
    current = aliased(SegmentResult)
    rows = (
        await session.execute(
            select(SegmentResult, BeatmapInput.source_sha256, AnalysisResult.head_object_count)
            .join(BeatmapInput, BeatmapInput.id == SegmentResult.input_id)
            .join(AnalysisResult, AnalysisResult.input_id == SegmentResult.input_id)
            .where(
                SegmentResult.id > after_id,
                SegmentResult.parser_version == parser,
                SegmentResult.configuration_sha256 == canonical_sha256(previous_config),
                SegmentResult.status == "complete",
                AnalysisResult.algorithm_version == algorithm,
                AnalysisResult.parser_version == parser,
                AnalysisResult.configuration_sha256 == basic_config,
                ~select(current.id)
                .where(
                    current.input_id == SegmentResult.input_id,
                    current.parser_version == parser,
                    current.configuration_sha256 == canonical_sha256(current_config),
                    current.status == "complete",
                )
                .exists(),
            )
            .order_by(SegmentResult.id)
            .limit(limit)
        )
    ).all()
    created = 0
    for row, source_sha256, total_notes in rows:
        start = perf_counter()
        source = await current_timeline(
            session, row.input_id, parser, identity_sha256=row.identity_sha256.hex()
        )
        if source is None or source.configuration != previous_config:
            raise RuntimeError("Compatible catalogue snapshot disappeared or changed")
        clone = replace(
            source,
            configuration=current_config,
            identity_sha256=segment_identity(source_sha256.hex(), parser, current_config),
            computed_at=datetime.now(UTC),
            elapsed_ms=(perf_counter() - start) * 1000,
        )
        created += await save_snapshot(session, row.input_id, clone, total_notes)
    return (rows[-1][0].id if rows else after_id), created
