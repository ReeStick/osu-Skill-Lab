from dataclasses import asdict, fields
from typing import Literal, cast

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis import map_skills
from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata, SegmentSnapshot, WindowValues
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.application.segment_preparation import segment_configuration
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
    if snapshot.status != "complete" and (snapshot.windows or snapshot.candidates):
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
    if snapshot.configuration.get("classification_version") == map_skills.VERSION:
        coverage = [
            dict(snapshot_id=snapshot_id, **asdict(s))
            for s in map_skills.summarize(snapshot.candidates, total_notes)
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
    return SegmentSnapshot(
        **asdict(metadata(row)),
        windows=tuple(window_values(w) for w in windows),
        candidates=tuple(candidate_values(c) for c in candidates),
    )
