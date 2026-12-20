from dataclasses import asdict, fields
from typing import Literal, cast

from sqlalchemy import func, insert, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import Subquery

from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata, SegmentSnapshot, WindowValues
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.analysis.skill_ranking import VERSION as RANKING_VERSION
from osu_skill_lab.analysis.skill_ranking import summarize_skills
from osu_skill_lab.application.lab_contracts import current_profile
from osu_skill_lab.application.segment_contracts import (
    SegmentSearch,
    SegmentSearchHit,
    SegmentSearchPage,
    SkillHit,
    SkillPage,
    SkillSearch,
)
from osu_skill_lab.application.segment_preparation import segment_configuration
from osu_skill_lab.infrastructure import lab_repository
from osu_skill_lab.infrastructure.models import AnalysisResult, BeatmapInput
from osu_skill_lab.infrastructure.segment_models import (
    MapSkill,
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


async def save_snapshot(session: AsyncSession, input_id: int, snapshot: SegmentSnapshot) -> bool:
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
    if snapshot.configuration.get("ranking_version") == RANKING_VERSION:
        summaries = [dict(snapshot_id=snapshot_id, **asdict(s)) for s in summarize_skills(snapshot)]
        if summaries:
            await session.execute(insert(MapSkill), summaries)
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


def _catalogue(search: str) -> tuple[Subquery, Subquery, bytes]:
    profile = current_profile()
    config = canonical_sha256(segment_configuration())
    catalogue = (
        select(AnalysisResult.id, AnalysisResult.input_id)
        .join(BeatmapInput)
        .where(
            AnalysisResult.algorithm_version == profile.algorithm_version,
            AnalysisResult.parser_version == profile.parser_version,
            AnalysisResult.configuration_sha256 == bytes.fromhex(profile.configuration_sha256),
        )
    )
    if search.strip():
        query = search.strip()
        catalogue = catalogue.where(
            or_(
                BeatmapInput.title.icontains(query, autoescape=True),
                BeatmapInput.artist.icontains(query, autoescape=True),
                BeatmapInput.difficulty_name.icontains(query, autoescape=True),
            )
        )
    current = catalogue.subquery()
    covered = (
        select(current.c.id, SegmentResult.id.label("snapshot_id"), SegmentResult.identity_sha256)
        .join(
            SegmentResult,
            SegmentResult.input_id == current.c.input_id,
        )
        .where(
            SegmentResult.configuration_sha256 == config,
            SegmentResult.parser_version == profile.parser_version,
            SegmentResult.status == "complete",
        )
        .subquery()
    )
    return current, covered, config


async def search_catalogue(session: AsyncSession, filters: SegmentSearch) -> SegmentSearchPage:
    current, covered, config = _catalogue(filters.q)
    total = await session.scalar(select(func.count()).select_from(current))
    available = await session.scalar(select(func.count()).select_from(covered))
    model: type[SegmentWindow] | type[SegmentCandidate] = (
        SegmentWindow if filters.candidate is None else SegmentCandidate
    )
    matches = (
        select(covered.c.id, covered.c.identity_sha256, model)
        .join(model, model.snapshot_id == covered.c.snapshot_id)
        .where(covered.c.id > filters.after_id)
    )
    if filters.candidate is not None:
        matches = matches.where(SegmentCandidate.candidate == filters.candidate)
    rate = (
        SegmentWindow.target_onsets_per_second
        if filters.candidate is None
        else SegmentCandidate.transitions_per_second
    )
    for column, value in (
        (model.note_count, filters.min_notes),
        (rate, filters.min_rate),
        (model.end_ms - model.start_ms, filters.min_duration_ms),
        (model.median_head_spacing_radii, filters.min_head_spacing_radii),
        (model.median_tail_spacing_radii, filters.min_tail_spacing_radii),
        (SegmentWindow.median_visible_heads, filters.min_visible_heads),
        (SegmentWindow.peak_movement_mass_radii, filters.min_movement_mass),
    ):
        if value is not None:
            matches = matches.where(column >= value)
    if filters.max_interval_ms is not None:
        matches = matches.where(model.median_interval_ms <= filters.max_interval_ms)
    # One earliest matching span per difficulty. Conditions apply to that exact row.
    results = (
        await session.execute(
            matches.distinct(covered.c.id)
            .order_by(covered.c.id, model.start_ms, model.ordinal)
            .limit(filters.limit + 1)
        )
    ).all()
    page = results[: filters.limit]
    rows, _ = await lab_repository.dataset_rows(
        session, None, limit=filters.limit, analysis_ids=[r[0] for r in page]
    )
    by_id = {row.analysis_id: row for row in rows}
    return SegmentSearchPage(
        rows=[
            SegmentSearchHit(
                row=by_id[r[0]],
                identity_sha256=r[1].hex(),
                evidence=window_values(r[2])
                if isinstance(r[2], SegmentWindow)
                else candidate_values(r[2]),
            )
            for r in page
        ],
        next_cursor=page[-1][0] if len(results) > filters.limit else None,
        covered_maps=available or 0,
        catalogue_maps=total or 0,
        configuration_sha256=config.hex(),
    )


async def search_skills(session: AsyncSession, filters: SkillSearch) -> SkillPage:
    current, covered, _ = _catalogue(filters.q)
    query = (
        select(covered.c.id, covered.c.identity_sha256, MapSkill, SegmentCandidate)
        .select_from(covered)
        .join(MapSkill, MapSkill.snapshot_id == covered.c.snapshot_id)
        .join(
            SegmentCandidate,
            (MapSkill.snapshot_id == SegmentCandidate.snapshot_id)
            & (MapSkill.evidence_ordinal == SegmentCandidate.ordinal),
        )
        .where(MapSkill.skill == filters.skill)
    )
    if filters.cursor:
        score, last_id = map(int, filters.cursor.split("."))
        if last_id > 2**63 - 1:
            raise ValueError("Invalid skill cursor")
        query = query.where(
            or_(MapSkill.score < score, (MapSkill.score == score) & (covered.c.id > last_id))
        )
    hits = (
        await session.execute(
            query.order_by(MapSkill.score.desc(), covered.c.id).limit(filters.limit + 1)
        )
    ).all()
    page = hits[: filters.limit]
    rows, _ = await lab_repository.dataset_rows(
        session, None, limit=filters.limit, analysis_ids=[r[0] for r in page]
    )
    by_id = {r.analysis_id: r for r in rows}
    return SkillPage(
        rows=[
            SkillHit(
                row=by_id[i],
                identity_sha256=identity.hex(),
                evidence=candidate_values(span),
                score=s.score,
                coverage=s.coverage,
                duration_ms=s.duration_ms,
                sections=s.sections,
                longest_transitions=s.longest_transitions,
                peak_movement_mass=s.peak_movement_mass,
            )
            for i, identity, s, span in page
            if i in by_id
        ],
        next_cursor=f"{page[-1][2].score}.{page[-1][0]}" if len(hits) > filters.limit else None,
        covered_maps=await session.scalar(select(func.count()).select_from(covered)) or 0,
        catalogue_maps=await session.scalar(select(func.count()).select_from(current)) or 0,
        ranking_version=RANKING_VERSION,
    )
