import operator
from dataclasses import asdict
from typing import Any

from sqlalchemy import Select, and_, exists, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.classifier import FAMILIES, MODEL_ID, TAGS
from osu_skill_lab.analysis.difficulty import DIFFICULTY_CONFIGURATION, canonical_sha256
from osu_skill_lab.analysis.map_skills import SKILLS
from osu_skill_lab.application.catalogue import (
    CatalogueFilters,
    CataloguePage,
    CatalogueRow,
    ClassifiedSkill,
    MapDetail,
    SkillVersion,
    StyleOverview,
    SyncStatus,
    search_terms,
)
from osu_skill_lab.application.preparation import pipeline_identity
from osu_skill_lab.application.segment_preparation import segment_configuration
from osu_skill_lab.infrastructure import analysis_repository, segment_repository
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult
from osu_skill_lab.infrastructure.job_models import CatalogueSync
from osu_skill_lab.infrastructure.models import (
    AnalysisResult,
    BeatmapInput,
    BeatmapSource,
    OsuBeatmapMatch,
    TagPrediction,
)
from osu_skill_lab.infrastructure.segment_models import MapSkill, MapSkillCoverage, SegmentResult


def coverage_value(row: MapSkillCoverage) -> ClassifiedSkill:
    definition = SKILLS[row.skill]
    return ClassifiedSkill(
        row.skill,
        row.covered_notes,
        row.coverage,
        row.sections,
        row.longest_notes,
        definition.group,
        definition.parent,
        row.is_main,
        row.difficulty_share,
        row.aim_share,
        row.speed_share,
    )


def public_catalogue() -> Select[Any]:
    algorithm, parser, configuration = pipeline_identity()
    current_config = canonical_sha256(segment_configuration())
    source_id = (
        select(BeatmapSource.requested_beatmap_id)
        .where(BeatmapSource.input_id == BeatmapInput.id)
        .order_by(BeatmapSource.id)
        .limit(1)
        .correlate(BeatmapInput)
        .scalar_subquery()
    )
    # Only source-backed inputs or official checksum matches enter the public catalogue.
    return (
        select(
            AnalysisResult,
            BeatmapInput,
            OsuBeatmapMatch,
            DifficultyResult.star_rating,
            SegmentResult.id.label("snapshot_id"),
            func.coalesce(OsuBeatmapMatch.beatmap_id, source_id).label("public_beatmap_id"),
        )
        .select_from(AnalysisResult)
        .join(BeatmapInput, BeatmapInput.id == AnalysisResult.input_id)
        .outerjoin(
            TagPrediction,
            and_(
                TagPrediction.analysis_id == AnalysisResult.id, TagPrediction.model_id == MODEL_ID
            ),
        )
        .outerjoin(OsuBeatmapMatch, OsuBeatmapMatch.input_id == BeatmapInput.id)
        .outerjoin(
            DifficultyResult,
            and_(
                DifficultyResult.input_id == BeatmapInput.id,
                DifficultyResult.parser_version == parser,
                DifficultyResult.configuration == asdict(DIFFICULTY_CONFIGURATION),
                DifficultyResult.status == "complete",
            ),
        )
        .outerjoin(
            SegmentResult,
            and_(
                SegmentResult.input_id == BeatmapInput.id,
                SegmentResult.parser_version == parser,
                SegmentResult.configuration_sha256 == current_config,
                SegmentResult.status == "complete",
            ),
        )
        .where(
            AnalysisResult.algorithm_version == algorithm,
            AnalysisResult.parser_version == parser,
            AnalysisResult.configuration_sha256 == configuration,
            or_(
                OsuBeatmapMatch.input_id.is_not(None),
                exists(select(BeatmapSource.id).where(BeatmapSource.input_id == BeatmapInput.id)),
            ),
        )
    )


def tag_filter(name: str) -> Any:
    return TagPrediction.tags.overlap([name, *FAMILIES.get(name, ())])


async def sync_status(session: AsyncSession) -> SyncStatus:
    state = await session.get(CatalogueSync, 1)
    revision = await session.scalar(select(func.max(BeatmapSource.id)))
    return SyncStatus(
        revision=revision or 0,
        imported=state.imported if state else 0,
        skipped=state.skipped if state else 0,
        archive=state.archive if state else None,
        completed_at=state.completed_at if state else None,
        checked_at=state.checked_at if state else None,
        issue=state.issue if state else None,
    )


async def styles(session: AsyncSession) -> StyleOverview:
    # Each difficulty counts once per family, even if several subtypes match.
    rating = DifficultyResult.star_rating
    bucket = func.least(10, func.floor(rating))
    statement = (
        public_catalogue()
        .with_only_columns(bucket, TagPrediction.tags, func.count())
        .where(rating >= 0, TagPrediction.analysis_id.is_not(None))
        .group_by(bucket, TagPrediction.tags)
    )
    counts = {name: [0] * 11 for name in TAGS}
    parents: dict[str, set[str]] = {}
    for family, members in FAMILIES.items():
        for member in members:
            parents.setdefault(member, set()).add(family)
    total = 0
    for level, tags, size in await session.execute(statement):
        total += size
        names = set(tags)
        for tag in tags:
            if tag in parents:
                names.update(parents[tag])
        for name in names.intersection(counts):
            counts[name][int(level)] += size
    return StyleOverview(counts=counts, rated_maps=total)


async def catalogue(session: AsyncSession, filters: CatalogueFilters) -> CataloguePage:
    base = public_catalogue()
    source_set = (
        select(BeatmapSource.metadata_beatmap_set_id)
        .where(BeatmapSource.input_id == BeatmapInput.id)
        .order_by(BeatmapSource.id)
        .limit(1)
        .correlate(BeatmapInput)
        .scalar_subquery()
    )
    words, bounds, query_tags = search_terms(filters.q)
    columns = {
        "sr": DifficultyResult.star_rating,
        "star": DifficultyResult.star_rating,
        "stars": DifficultyResult.star_rating,
        "ar": AnalysisResult.approach_rate,
        "od": AnalysisResult.overall_difficulty,
        "cs": AnalysisResult.circle_size,
        "hp": AnalysisResult.hp_drain_rate,
        "bpm": AnalysisResult.red_bpm_max,
        "length": AnalysisResult.object_start_span_ms / 1000,
    }
    comparisons = {
        "<": operator.lt,
        ">": operator.gt,
        "=": operator.eq,
        "==": operator.eq,
        "<=": operator.le,
        ">=": operator.ge,
        "!=": operator.ne,
    }
    for key, op, value in bounds:
        base = base.where(comparisons[op](columns[key], value))
    for raw in set(filters.tag + query_tags):
        name = raw.removeprefix("-").lower()
        if name not in TAGS:
            raise ValueError("Неизвестный тег")
        match_tag = tag_filter(name)
        base = base.where(~match_tag if raw.startswith("-") else match_tag)
    for word in words:
        base = base.where(
            or_(
                *[
                    column.icontains(word, autoescape=True)
                    for column in (
                        BeatmapInput.title,
                        BeatmapInput.artist,
                        BeatmapInput.creator,
                        BeatmapInput.difficulty_name,
                        OsuBeatmapMatch.title,
                        OsuBeatmapMatch.artist,
                        OsuBeatmapMatch.set_creator,
                        OsuBeatmapMatch.difficulty_name,
                    )
                ]
            )
        )
    for column, low, high in (
        (DifficultyResult.star_rating, filters.min_sr, filters.max_sr),
        (AnalysisResult.approach_rate, filters.min_ar, filters.max_ar),
        (AnalysisResult.overall_difficulty, filters.min_od, filters.max_od),
    ):
        if low is not None:
            base = base.where(column >= low)
        if high is not None:
            base = base.where(column <= high)
    count_base = base.add_columns(TagPrediction.analysis_id.label("classified_id")).subquery()
    total, classified, covered = (
        await session.execute(
            select(
                func.count(),
                func.count(count_base.c.classified_id),
                func.count(count_base.c.snapshot_id),
            ).select_from(count_base)
        )
    ).one()
    score = MapSkillCoverage.difficulty_share if filters.skill else literal(0.0)
    if filters.skill:
        base = base.join(
            MapSkillCoverage,
            and_(
                MapSkillCoverage.snapshot_id == SegmentResult.id,
                MapSkillCoverage.skill == filters.skill,
                MapSkillCoverage.is_main.is_(True),
            ),
        )
    if filters.cursor:
        raw_rank, raw_id = filters.cursor.split(":")
        rank, row_id = float(raw_rank), int(raw_id)
        if not 0 <= rank <= 1 or row_id > 2**63 - 1:
            raise ValueError("Invalid catalogue cursor")
        after_id = AnalysisResult.id < row_id if filters.newest else AnalysisResult.id > row_id
        base = base.where(or_(score < rank, and_(score == rank, after_id)))
    hits = (
        await session.execute(
            base.add_columns(
                score, TagPrediction.tags, func.coalesce(OsuBeatmapMatch.beatmap_set_id, source_set)
            )
            .order_by(
                score.desc(), AnalysisResult.id.desc() if filters.newest else AnalysisResult.id
            )
            .limit(filters.limit + 1)
        )
    ).all()
    page = hits[: filters.limit]
    snapshot_ids = [hit[4] for hit in page if hit[4] is not None]
    skills = await session.scalars(
        select(MapSkillCoverage)
        .where(
            MapSkillCoverage.snapshot_id.in_(snapshot_ids),
            MapSkillCoverage.is_main.is_(True),
        )
        .order_by(MapSkillCoverage.difficulty_share.desc().nulls_last(), MapSkillCoverage.skill)
    )
    tags: dict[int, list[ClassifiedSkill]] = {}
    for skill in skills:
        tags.setdefault(skill.snapshot_id, []).append(coverage_value(skill))
    rows = []
    for result, source, match, sr, snapshot_id, beatmap_id, _, predictions, set_id in page:
        rows.append(
            CatalogueRow(
                analysis_id=result.id,
                predictions=predictions,
                title=match.title if match else source.title,
                artist=match.artist if match else source.artist,
                creator=match.set_creator if match else source.creator,
                difficulty_name=match.difficulty_name if match else source.difficulty_name,
                beatmap_id=beatmap_id,
                beatmap_set_id=set_id,
                sr=sr,
                ar=result.approach_rate,
                od=result.overall_difficulty,
                current=snapshot_id is not None,
                tags=tags.get(snapshot_id, []),
            )
        )
    return CataloguePage(
        rows=rows,
        catalogue_maps=total or 0,
        classified_maps=classified,
        covered_maps=covered or 0,
        next_cursor=f"{page[-1][6]}:{page[-1][0].id}" if len(hits) > filters.limit else None,
    )


async def detail(session: AsyncSession, analysis_id: int) -> MapDetail | None:
    record = await analysis_repository.get_analysis(session, analysis_id)
    if record is None:
        return None
    snapshots = await session.scalars(
        select(SegmentResult)
        .where(
            SegmentResult.input_id == record.beatmap.input_id,
            SegmentResult.parser_version == record.parser_version,
        )
        .order_by(SegmentResult.computed_at.desc(), SegmentResult.id.desc())
    )
    versions = []
    current_identity = None
    for snapshot in snapshots:
        if snapshot.configuration == segment_configuration():
            current_identity = snapshot.identity_sha256.hex()
        skills = await session.scalars(
            select(MapSkillCoverage)
            .where(MapSkillCoverage.snapshot_id == snapshot.id)
            .order_by(
                func.coalesce(MapSkillCoverage.difficulty_share, MapSkillCoverage.coverage).desc(),
                MapSkillCoverage.skill,
            )
        )
        legacy = await session.scalars(select(MapSkill).where(MapSkill.snapshot_id == snapshot.id))
        versions.append(
            SkillVersion(
                snapshot=segment_repository.metadata(snapshot),
                skills=[coverage_value(s) for s in skills],
                legacy_coverage={s.skill: s.coverage for s in legacy},
            )
        )
    predictions = await session.scalar(
        select(TagPrediction.tags).where(
            TagPrediction.analysis_id == analysis_id, TagPrediction.model_id == MODEL_ID
        )
    )
    return MapDetail(
        predictions=predictions,
        analysis=record,
        current_identity=current_identity,
        versions=versions,
    )
