import math
import operator
from dataclasses import asdict
from typing import Any

from sqlalchemy import Select, and_, exists, func, literal, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis import skill_trial
from osu_skill_lab.analysis.classifier import FAMILIES, MODEL_ID, TAGS
from osu_skill_lab.analysis.difficulty import DIFFICULTY_CONFIGURATION, canonical_sha256
from osu_skill_lab.analysis.map_skills import SKILLS
from osu_skill_lab.analysis.skill_profile import ACTIVE, role
from osu_skill_lab.application.catalogue import (
    LOW_SR_EXCEPTIONS,
    TAG_MIN_SR,
    CatalogueFilters,
    CataloguePage,
    CatalogueRow,
    ClassifiedSkill,
    MapDetail,
    SkillVersion,
    StyleOverview,
    SyncStatus,
    TagScope,
    WeightedTag,
    search_terms,
    visible_predictions,
)
from osu_skill_lab.application.preparation import pipeline_identity
from osu_skill_lab.application.segment_preparation import segment_configuration
from osu_skill_lab.application.skill_profile import trial_leaders_id, trial_model_id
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


def weighted_value(skill: MapSkillCoverage) -> WeightedTag | None:
    for name, key in ACTIVE.items():
        if key == skill.skill and skill.difficulty_share is not None:
            return WeightedTag(
                tag=name,
                role=role(skill.is_main, skill.difficulty_share),
                difficulty_share=skill.difficulty_share,
                note_coverage=skill.coverage,
                episodes=skill.sections,
            )
    return None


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


def public_catalogue(model_id: str = MODEL_ID) -> Select[Any]:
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
                TagPrediction.analysis_id == AnalysisResult.id, TagPrediction.model_id == model_id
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


def trial_visible(names: list[str], sr: float | None) -> list[str]:
    if sr is None or sr >= TAG_MIN_SR:
        return names
    return [k for k in names if k in TRIAL_LOW_SR]


TRIAL_LOW_SR = LOW_SR_EXCEPTIONS | {"sliders"}


def trial_tags(
    names: list[str] | None, scores: list[float] | None, sr: float | None, primary: list[str]
) -> list[WeightedTag] | None:
    if names is None or scores is None:
        return None
    values = dict(zip(names, scores, strict=True))
    visible = trial_visible(names, sr)
    return [
        WeightedTag(
            tag=k,
            role="primary" if k in primary else "secondary",
            difficulty_share=values[k],
            note_coverage=None,
            episodes=None,
        )
        for k in sorted(visible, key=lambda k: (k not in primary, -values[k], k))
    ]


async def styles(session: AsyncSession, scope: TagScope = "model") -> StyleOverview:
    # Each difficulty counts once per family, even if several subtypes match.
    rating = DifficultyResult.star_rating
    bucket = func.least(10, func.floor(rating))
    if scope in ("primary", "any"):
        source = public_catalogue().where(rating >= 0, SegmentResult.id.is_not(None))
        total = await session.scalar(source.with_only_columns(func.count()))
        query = (
            source.where(rating >= TAG_MIN_SR)
            .join(MapSkillCoverage, MapSkillCoverage.snapshot_id == SegmentResult.id)
            .where(MapSkillCoverage.skill.in_(list(ACTIVE.values())))
        )
        if scope == "primary":
            query = query.where(MapSkillCoverage.is_main)
        cells = {tag: [0] * 11 for tag in ACTIVE}
        family_names = {v: k for k, v in ACTIVE.items()}
        for level, skill, size in await session.execute(
            query.with_only_columns(bucket, MapSkillCoverage.skill, func.count()).group_by(
                bucket, MapSkillCoverage.skill
            )
        ):
            cells[family_names[skill]][int(level)] = size
        return StyleOverview(counts=cells, rated_maps=total or 0)
    trial = scope == "trial"
    statement = (
        public_catalogue(trial_model_id() if trial else MODEL_ID)
        .with_only_columns(bucket, TagPrediction.tags, func.count())
        .where(rating >= 0, TagPrediction.analysis_id.is_not(None))
        .group_by(bucket, TagPrediction.tags)
    )
    counts = {name: [0] * 11 for name in (skill_trial.TAGS if trial else TAGS)}
    parents: dict[str, set[str]] = {}
    for family, members in FAMILIES.items():
        for member in members:
            parents.setdefault(member, set()).add(family)
    total = 0
    for level, tags, size in await session.execute(statement):
        total += size
        names = (
            set(tags)
            if level >= TAG_MIN_SR
            else set(tags).intersection(TRIAL_LOW_SR if trial else LOW_SR_EXCEPTIONS)
        )
        for tag in () if trial else tuple(names):
            if tag in parents:
                names.update(parents[tag])
        for name in names.intersection(counts):
            counts[name][int(level)] += size
    return StyleOverview(counts=counts, rated_maps=total)


def after_cursor(filters: CatalogueFilters, score: Any, identifier: Any, newest: bool) -> Any:
    if not filters.cursor:
        return true()
    raw_rank, raw_id = filters.cursor.split(":")
    rank, row_id = float(raw_rank), int(raw_id)
    if (
        not math.isfinite(rank)
        or row_id > 2**63 - 1
        or (filters.sort in ("match", "recent") and not 0 <= rank <= 1)
    ):
        raise ValueError("Invalid catalogue cursor")
    after_id = identifier < row_id if newest else identifier > row_id
    return or_(score < rank, and_(score == rank, after_id))


def with_set_id(base: Select[Any]) -> tuple[Select[Any], Any]:
    # Same preference as row metadata, without one correlated lookup per hit.
    first = (
        select(BeatmapSource.input_id, BeatmapSource.metadata_beatmap_set_id)
        .distinct(BeatmapSource.input_id)
        .order_by(BeatmapSource.input_id, BeatmapSource.id)
        .subquery()
    )
    return (
        base.outerjoin(first, first.c.input_id == BeatmapInput.id),
        func.coalesce(OsuBeatmapMatch.beatmap_set_id, first.c.metadata_beatmap_set_id),
    )


async def grouped_page(
    session: AsyncSession, base: Select[Any], score: Any, filters: CatalogueFilters, newest: bool
) -> tuple[list[int], int, int, int, int, str | None]:
    base, sid = with_set_id(base)
    groups = (
        base.with_only_columns(
            sid.label("sid"),
            func.max(score).label("rank"),
            (func.max(AnalysisResult.id) if newest else func.min(AnalysisResult.id)).label("tie"),
            func.array_agg(AnalysisResult.id).label("ids"),
            func.count().label("size"),
            func.count(TagPrediction.analysis_id).label("classified"),
            func.count(SegmentResult.id).label("covered"),
        )
        .group_by(sid)
        .cte("matching_sets")
    )
    g = groups.c
    counts = select(
        func.sum(g.size).label("maps"),
        func.sum(g.classified).label("classified"),
        func.sum(g.covered).label("covered"),
        func.count().label("sets"),
    ).subquery()
    order = g.tie.desc() if newest else g.tie
    page = (
        select(g.rank, g.tie, g.ids)
        .where(after_cursor(filters, g.rank, g.tie, newest))
        .order_by(g.rank.desc(), order)
        .limit(filters.limit + 1)
        .subquery()
    )
    hits = (
        await session.execute(
            select(counts, page)
            .select_from(counts.outerjoin(page, true()))
            .order_by(page.c.rank.desc(), page.c.tie.desc() if newest else page.c.tie)
        )
    ).all()
    first = hits[0]
    ids = [i for h in hits[: filters.limit] for i in (h.ids or [])]
    cursor = None
    if len(hits) > filters.limit:
        last = hits[filters.limit - 1]
        cursor = f"{last.rank}:{last.tie}"
    return (
        ids,
        int(first.maps or 0),
        int(first.classified or 0),
        int(first.covered or 0),
        first.sets,
        cursor,
    )


async def set_leaders(
    session: AsyncSession, ids: set[int], trial: bool = False
) -> dict[int, list[str]]:
    if not ids:
        return {}
    base, sid = with_set_id(public_catalogue(trial_leaders_id() if trial else MODEL_ID))
    if trial:
        leaders: dict[int, set[str]] = {sid_: set() for sid_ in ids}
        rows = base.with_only_columns(sid, TagPrediction.tags, DifficultyResult.star_rating).where(
            sid.in_(ids), TagPrediction.analysis_id.is_not(None)
        )
        for key, names, sr in await session.execute(rows):
            leaders[key].update(trial_visible(names, sr))
        return {key: sorted(names) for key, names in leaders.items()}
    families = {kind: name for name, kind in ACTIVE.items()}
    query = (
        base.join(MapSkillCoverage, MapSkillCoverage.snapshot_id == SegmentResult.id)
        .with_only_columns(sid, MapSkillCoverage.skill)
        .where(
            sid.in_(ids),
            MapSkillCoverage.is_main,
            MapSkillCoverage.skill.in_(list(families)),
            or_(DifficultyResult.star_rating.is_(None), DifficultyResult.star_rating >= TAG_MIN_SR),
        )
        .distinct()
    )
    pairs: dict[int, set[str]] = {i: set() for i in ids}
    for key, kind in await session.execute(query):
        pairs[key].add(families[kind])
    return {i: sorted(tags) for i, tags in pairs.items()}


async def catalogue(session: AsyncSession, filters: CatalogueFilters) -> CataloguePage:
    trial = filters.scope == "trial"
    base = public_catalogue(trial_model_id() if trial else MODEL_ID)
    if trial:
        base = base.where(TagPrediction.analysis_id.is_not(None))
    rating = DifficultyResult.star_rating
    eligible = or_(rating.is_(None), rating >= TAG_MIN_SR)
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
    weighted = filters.scope in ("primary", "any")
    if weighted:
        # Missing measurements must not pass even a negative filter.
        base = base.where(SegmentResult.id.is_not(None))
    focus = None
    for raw in dict.fromkeys(filters.tag + query_tags):
        name = raw.removeprefix("-").lower()
        if trial:
            if name not in skill_trial.TAGS:
                raise ValueError("Неизвестный тег")
            match_tag = TagPrediction.tags.overlap([name])
            if name not in TRIAL_LOW_SR:
                match_tag = and_(eligible, match_tag)
            if focus is None and not raw.startswith("-"):
                focus = TagPrediction.scores[func.array_position(TagPrediction.tags, name)]
        elif weighted:
            if name not in ACTIVE:
                raise ValueError("Для этого тега пока нет расчёта сложности")
            match_rows = (
                select(MapSkillCoverage.difficulty_share)
                .where(
                    MapSkillCoverage.snapshot_id == SegmentResult.id,
                    MapSkillCoverage.skill == ACTIVE[name],
                )
                .correlate(SegmentResult)
            )
            if filters.scope == "primary":
                match_rows = match_rows.where(MapSkillCoverage.is_main)
            match_tag = and_(eligible, match_rows.exists())
            if focus is None and not raw.startswith("-"):
                focus = match_rows.scalar_subquery()
        else:
            if name not in TAGS:
                raise ValueError("Неизвестный тег")
            match_tag = tag_filter(name)
            if name not in LOW_SR_EXCEPTIONS:
                match_tag = and_(eligible, match_tag)
            base = base.where(TagPrediction.analysis_id.is_not(None))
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
    score: Any = MapSkillCoverage.difficulty_share if filters.skill else literal(0.0)
    if focus is not None:
        score = focus
    if filters.skill:
        base = base.where(eligible).join(
            MapSkillCoverage,
            and_(
                MapSkillCoverage.snapshot_id == SegmentResult.id,
                MapSkillCoverage.skill == filters.skill,
                MapSkillCoverage.is_main.is_(True),
            ),
        )
    if filters.sort == "stars_desc":
        score = func.coalesce(rating, -1.0)
    elif filters.sort == "stars_asc":
        score = func.coalesce(-rating, -1e9)
    elif filters.sort == "recent":
        score = literal(0.0)

    grouped = filters.group == "set"
    newest = filters.newest or filters.sort == "recent"
    total_sets = None
    next_cursor = None
    if grouped:
        # Page whole sets before hydrating rows. A filter affects matching difficulties
        # and the set's sort rank, but never narrows the union of primary tags.
        page_ids, total, classified, covered, total_sets, next_cursor = await grouped_page(
            session, base, score, filters, newest
        )
        base = base.where(AnalysisResult.id.in_(page_ids))
    else:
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
        base = base.where(after_cursor(filters, score, AnalysisResult.id, newest))

    source_set = (
        select(BeatmapSource.metadata_beatmap_set_id)
        .where(BeatmapSource.input_id == BeatmapInput.id)
        .order_by(BeatmapSource.id)
        .limit(1)
        .correlate(BeatmapInput)
        .scalar_subquery()
    )
    statement = base.add_columns(
        score,
        TagPrediction.tags,
        func.coalesce(OsuBeatmapMatch.beatmap_set_id, source_set),
        TagPrediction.scores if trial else literal(None),
    ).order_by(score.desc(), AnalysisResult.id.desc() if newest else AnalysisResult.id)
    hits = (
        await session.execute(statement if grouped else statement.limit(filters.limit + 1))
    ).all()
    if grouped:
        # Keep the page order even when different sets have identical top ratings.
        positions = dict(zip(page_ids, range(len(page_ids)), strict=True))
        first_by_set: dict[int, int] = {}
        for hit in hits:
            first_by_set[hit[8]] = min(
                positions[hit[0].id], first_by_set.get(hit[8], len(page_ids))
            )
        hits = sorted(hits, key=lambda hit: first_by_set[hit[8]])
    page = hits if grouped else hits[: filters.limit]
    if not grouped and len(hits) > filters.limit:
        next_cursor = f"{page[-1][6]}:{page[-1][0].id}"
    primary: dict[int, list[str]] = {}
    if trial and page:
        primary = {
            aid: names
            for aid, names in await session.execute(
                select(TagPrediction.analysis_id, TagPrediction.tags).where(
                    TagPrediction.model_id == trial_leaders_id(),
                    TagPrediction.analysis_id.in_([hit[0].id for hit in page]),
                )
            )
        }
    snapshot_ids = [hit[4] for hit in page if hit[4] is not None and not trial]
    skills = await session.scalars(
        select(MapSkillCoverage)
        .where(
            MapSkillCoverage.snapshot_id.in_(snapshot_ids),
        )
        .order_by(MapSkillCoverage.difficulty_share.desc().nulls_last(), MapSkillCoverage.skill)
    )
    tags: dict[int, list[ClassifiedSkill]] = {}
    profiles: dict[int, list[WeightedTag]] = {}
    for skill in skills:
        if skill.is_main:
            tags.setdefault(skill.snapshot_id, []).append(coverage_value(skill))
        if (item := weighted_value(skill)) is not None:
            profiles.setdefault(skill.snapshot_id, []).append(item)
    rows = []
    for result, source, match, sr, snapshot_id, beatmap_id, _, predictions, set_id, scores in page:
        restricted = sr is not None and sr < TAG_MIN_SR
        rows.append(
            CatalogueRow(
                analysis_id=result.id,
                predictions=None if trial else visible_predictions(predictions, sr),
                weighted_tags=trial_tags(predictions, scores, sr, primary[result.id])
                if trial
                else ([] if restricted else profiles.get(snapshot_id, []))
                if snapshot_id is not None
                else None,
                title=match.title if match else source.title,
                artist=match.artist if match else source.artist,
                creator=match.set_creator if match else source.creator,
                difficulty_name=match.difficulty_name if match else source.difficulty_name,
                beatmap_id=beatmap_id,
                beatmap_set_id=set_id,
                sr=sr,
                ar=result.approach_rate,
                od=result.overall_difficulty,
                current=trial or snapshot_id is not None,
                tags=[] if restricted else tags.get(snapshot_id, []),
            )
        )
    return CataloguePage(
        rows=rows,
        catalogue_maps=total or 0,
        classified_maps=classified,
        available_tags=skill_trial.TAGS if trial else tuple(ACTIVE) if weighted else TAGS,
        covered_maps=(total if trial else covered) or 0,
        next_cursor=next_cursor,
        catalogue_sets=total_sets,
        set_leaders=await set_leaders(
            session, {row.beatmap_set_id for row in rows if row.beatmap_set_id}, trial
        )
        if grouped or trial
        else {},
    )


async def detail(
    session: AsyncSession, analysis_id: int, scope: TagScope = "model"
) -> MapDetail | None:
    record = await analysis_repository.get_analysis(session, analysis_id)
    if record is None:
        return None
    sr = next(
        (
            d.values.star_rating
            for d in record.difficulty_snapshots
            if d.status == "complete"
            and d.configuration == DIFFICULTY_CONFIGURATION
            and d.values is not None
        ),
        None,
    )
    snapshots = await session.scalars(
        select(SegmentResult)
        .where(
            SegmentResult.input_id == record.beatmap.input_id,
            SegmentResult.parser_version == record.parser_version,
        )
        .order_by(SegmentResult.computed_at.desc(), SegmentResult.id.desc())
    )
    versions = []
    weighted = None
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
        skill_rows = list(skills)
        if current_identity == snapshot.identity_sha256.hex() and snapshot.status == "complete":
            weighted = [v for row in skill_rows if (v := weighted_value(row)) is not None]
        legacy = await session.scalars(select(MapSkill).where(MapSkill.snapshot_id == snapshot.id))
        versions.append(
            SkillVersion(
                snapshot=segment_repository.metadata(snapshot),
                skills=[coverage_value(s) for s in skill_rows],
                legacy_coverage={s.skill: s.coverage for s in legacy},
            )
        )
    predictions = await session.scalar(
        select(TagPrediction.tags).where(
            TagPrediction.analysis_id == analysis_id, TagPrediction.model_id == MODEL_ID
        )
    )
    if scope == "trial":
        trial = await session.get(TagPrediction, (analysis_id, trial_model_id()))
        leaders = await session.get(TagPrediction, (analysis_id, trial_leaders_id()))
        return MapDetail(
            sr=sr,
            weighted_tags=trial_tags(trial.tags, trial.scores, sr, leaders.tags)
            if trial and leaders
            else None,
            predictions=None,
            analysis=record,
            current_identity=current_identity,
            versions=versions,
        )
    return MapDetail(
        sr=sr,
        weighted_tags=[]
        if weighted is not None and sr is not None and sr < TAG_MIN_SR
        else weighted,
        predictions=visible_predictions(predictions, sr),
        analysis=record,
        current_identity=current_identity,
        versions=versions,
    )
