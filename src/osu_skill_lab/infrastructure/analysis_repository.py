from dataclasses import asdict, fields
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata
from osu_skill_lab.analysis.classifier import MODEL_ID
from osu_skill_lab.analysis.difficulty import (
    DIFFICULTY_CONFIGURATION,
    DifficultySnapshot,
    canonical_sha256,
    difficulty_identity,
)
from osu_skill_lab.analysis.features import BasicFeatures
from osu_skill_lab.analysis.models import DifficultySettings
from osu_skill_lab.application.contracts import (
    AnalysisPage,
    AnalysisRecord,
    BeatmapIdentity,
    SaveAnalysisOutcome,
)
from osu_skill_lab.application.osu_metadata import OsuMetadata
from osu_skill_lab.application.preparation import PreparedAnalysis, pipeline_identity
from osu_skill_lab.application.segment_preparation import segment_configuration, segment_identity
from osu_skill_lab.application.sources import SourceObservation
from osu_skill_lab.infrastructure import (
    difficulty_repository,
    segment_repository,
    source_repository,
)
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult
from osu_skill_lab.infrastructure.models import (
    AnalysisResult,
    BeatmapInput,
    OsuBeatmapMatch,
    TagPrediction,
)
from osu_skill_lab.infrastructure.segment_models import SegmentResult


def current_results(
    *, difficulty: bool = True, segments: bool = False, legacy: bool = False
) -> Select[Any]:
    """Only reuse complete outputs for the exact requested pipeline."""
    algorithm, parser, config = pipeline_identity()
    query = (
        select(AnalysisResult.id, BeatmapInput)
        .select_from(AnalysisResult)
        .join(BeatmapInput, BeatmapInput.id == AnalysisResult.input_id)
        .where(
            AnalysisResult.algorithm_version == algorithm,
            AnalysisResult.parser_version == parser,
            AnalysisResult.configuration_sha256 == config,
        )
    )
    if difficulty:
        query = (
            query.join(TagPrediction, TagPrediction.analysis_id == AnalysisResult.id)
            .join(DifficultyResult, DifficultyResult.input_id == BeatmapInput.id)
            .where(
                TagPrediction.model_id == MODEL_ID,
                DifficultyResult.parser_version == parser,
                DifficultyResult.configuration == asdict(DIFFICULTY_CONFIGURATION),
                DifficultyResult.status == "complete",
            )
        )
    if segments:
        query = query.join(SegmentResult, SegmentResult.input_id == BeatmapInput.id).where(
            SegmentResult.parser_version == parser,
            SegmentResult.configuration_sha256 == canonical_sha256(segment_configuration(legacy)),
            SegmentResult.status == "complete",
        )
    return query


def _record(
    result: AnalysisResult,
    source: BeatmapInput,
    match: OsuBeatmapMatch | None,
    sources: tuple[SourceObservation, ...] = (),
    snapshots: tuple[DifficultySnapshot, ...] = (),
    segments: tuple[SegmentMetadata, ...] = (),
) -> AnalysisRecord:
    metadata = (
        OsuMetadata(
            match.beatmap_id,
            match.beatmap_set_id,
            match.source_md5.hex(),
            match.title,
            match.artist,
            match.set_creator,
            match.creator_id,
            match.difficulty_name,
            match.status,
            match.last_updated,
            match.fetched_at,
            match.api_response_version,
            match.metadata_schema_version,
        )
        if match is not None
        else None
    )
    return AnalysisRecord(
        result.id,
        BeatmapIdentity(
            source.id,
            source.source_sha256.hex(),
            source.source_md5.hex(),
            source.byte_size,
            source.format_version,
            source.ruleset,
            source.claimed_beatmap_id,
            source.claimed_beatmap_set_id,
            source.title,
            source.artist,
            source.creator,
            source.difficulty_name,
            source.metadata_parser_version,
            "checksum_match" if match is not None else "unverified",
            metadata,
            (
                source.claimed_beatmap_id in {None, match.beatmap_id}
                and source.claimed_beatmap_set_id in {None, match.beatmap_set_id}
                if match is not None
                and (
                    source.claimed_beatmap_id is not None
                    or source.claimed_beatmap_set_id is not None
                )
                else None
            ),
            sources,
        ),
        result.algorithm_version,
        result.parser_version,
        result.configuration,
        result.configuration_sha256.hex(),
        DifficultySettings(
            **{field.name: getattr(result, field.name) for field in fields(DifficultySettings)}
        ),
        result.stack_leniency,
        BasicFeatures(
            **{field.name: getattr(result, field.name) for field in fields(BasicFeatures)}
        ),
        result.created_at,
        snapshots,
        segments,
    )


async def get_analysis(session: AsyncSession, analysis_id: int) -> AnalysisRecord | None:
    row = (
        await session.execute(
            select(AnalysisResult, BeatmapInput, OsuBeatmapMatch)
            .select_from(AnalysisResult)
            .join(BeatmapInput, AnalysisResult.input_id == BeatmapInput.id)
            .outerjoin(OsuBeatmapMatch, OsuBeatmapMatch.input_id == BeatmapInput.id)
            .where(AnalysisResult.id == analysis_id)
        )
    ).one_or_none()
    if row is None:
        return None
    sources = await source_repository.list_sources(session, [row[1].id])
    snapshots = await difficulty_repository.list_snapshots(session, [row[1].id])
    segments = await segment_repository.list_snapshots(session, [row[1].id])
    return _record(
        row[0],
        row[1],
        row[2],
        sources=sources.get(row[1].id, ()),
        snapshots=snapshots.get(row[1].id, ()),
        segments=segments.get(row[1].id, ()),
    )


async def list_analyses(
    session: AsyncSession, *, limit: int, after_id: int, claimed_beatmap_id: int | None = None
) -> AnalysisPage:
    query = (
        select(AnalysisResult, BeatmapInput, OsuBeatmapMatch)
        .select_from(AnalysisResult)
        .join(BeatmapInput, AnalysisResult.input_id == BeatmapInput.id)
        .outerjoin(OsuBeatmapMatch, OsuBeatmapMatch.input_id == BeatmapInput.id)
        .where(AnalysisResult.id > after_id)
    )
    if claimed_beatmap_id is not None:
        query = query.where(BeatmapInput.claimed_beatmap_id == claimed_beatmap_id)
    rows = (await session.execute(query.order_by(AnalysisResult.id).limit(limit + 1))).all()
    sources = await source_repository.list_sources(
        session, list({row[1].id for row in rows[:limit]})
    )
    snapshots = await difficulty_repository.list_snapshots(
        session, list({row[1].id for row in rows[:limit]})
    )
    segments = await segment_repository.list_snapshots(
        session, list({row[1].id for row in rows[:limit]})
    )
    items = tuple(
        _record(
            row[0],
            row[1],
            row[2],
            sources=sources.get(row[1].id, ()),
            snapshots=snapshots.get(row[1].id, ()),
            segments=segments.get(row[1].id, ()),
        )
        for row in rows[:limit]
    )
    return AnalysisPage(items, items[-1].id if len(rows) > limit else None)


async def persist_analysis(
    session: AsyncSession, candidate: PreparedAnalysis
) -> tuple[int, int, bool]:
    snapshot = candidate.engine_difficulty
    segment = candidate.segment_snapshot
    if segment is not None and (
        segment.parser_version != candidate.parser_version
        or segment.identity_sha256
        != segment_identity(
            candidate.source_sha256.hex(), candidate.parser_version, segment.configuration
        )
    ):
        raise ValueError("Segment snapshot belongs to a different input or configuration")
    if snapshot is not None and (
        snapshot.parser_version != candidate.parser_version
        or snapshot.identity_sha256
        != difficulty_identity(
            candidate.source_sha256.hex(), candidate.parser_version, snapshot.configuration
        )
    ):
        raise ValueError("Difficulty snapshot belongs to a different input or configuration")
    metadata = candidate.metadata
    input_id = await session.scalar(
        insert(BeatmapInput)
        .values(
            source_sha256=candidate.source_sha256,
            source_md5=candidate.source_md5,
            byte_size=candidate.byte_size,
            format_version=candidate.format_version,
            ruleset=0,
            claimed_beatmap_id=metadata.beatmap_id,
            claimed_beatmap_set_id=metadata.beatmap_set_id,
            title=metadata.title,
            artist=metadata.artist,
            creator=metadata.creator,
            difficulty_name=metadata.version,
            metadata_parser_version=candidate.parser_version,
        )
        .on_conflict_do_nothing(index_elements=[BeatmapInput.source_sha256])
        .returning(BeatmapInput.id)
    )
    if input_id is None:
        # Separate statement gets a fresh READ COMMITTED snapshot after a conflicting insert.
        input_id = await session.scalar(
            select(BeatmapInput.id).where(BeatmapInput.source_sha256 == candidate.source_sha256)
        )
    if input_id is None:
        raise RuntimeError("Input conflict resolved without a visible row")
    result_id = await session.scalar(
        insert(AnalysisResult)
        .values(
            input_id=input_id,
            algorithm_version=candidate.algorithm_version,
            parser_version=candidate.parser_version,
            configuration=candidate.configuration,
            configuration_sha256=candidate.configuration_sha256,
            stack_leniency=candidate.stack_leniency,
            **asdict(candidate.difficulty),
            **asdict(candidate.features),
        )
        .on_conflict_do_nothing(constraint="uq_analysis_results_identity")
        .returning(AnalysisResult.id)
    )
    created = result_id is not None
    if result_id is None:
        result_id = await session.scalar(
            select(AnalysisResult.id).where(
                AnalysisResult.input_id == input_id,
                AnalysisResult.algorithm_version == candidate.algorithm_version,
                AnalysisResult.parser_version == candidate.parser_version,
                AnalysisResult.configuration_sha256 == candidate.configuration_sha256,
            )
        )
    if result_id is None:
        raise RuntimeError("Analysis conflict resolved without a visible row")
    if snapshot is not None:
        created = await difficulty_repository.save_snapshot(session, input_id, snapshot) or created
    if segment is not None:
        created = (
            await segment_repository.save_snapshot(
                session, input_id, segment, candidate.features.head_object_count
            )
            or created
        )
    prediction = candidate.prediction
    if prediction is not None:
        if (
            prediction.source_sha256 != candidate.source_sha256.hex()
            or prediction.model_id != MODEL_ID
        ):
            raise ValueError("Prediction input or classifier mismatch")
        saved = await session.scalar(
            insert(TagPrediction)
            .values(
                analysis_id=result_id,
                model_id=prediction.model_id,
                tags=[name for name, _ in prediction.scores],
                scores=[value for _, value in prediction.scores],
            )
            .on_conflict_do_nothing()
            .returning(TagPrediction.analysis_id)
        )
        created = created or saved is not None
    return input_id, result_id, created


async def save_analysis(session: AsyncSession, candidate: PreparedAnalysis) -> SaveAnalysisOutcome:
    _, result_id, created = await persist_analysis(session, candidate)
    record = await get_analysis(session, result_id)
    if record is None:
        raise RuntimeError("Saved analysis is not visible")
    return SaveAnalysisOutcome(record, created)
