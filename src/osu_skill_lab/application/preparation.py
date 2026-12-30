"""Pure process-worker entry point. Only compact records leave the worker."""

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from osu_skill_lab.analysis.catalogue_segments import SegmentSnapshot
from osu_skill_lab.analysis.classifier import MODEL_ID, Prediction, predict
from osu_skill_lab.analysis.difficulty import (
    DIFFICULTY_CONFIGURATION,
    DifficultySnapshot,
    canonical_sha256,
)
from osu_skill_lab.analysis.features import ALGORITHM_VERSION, BasicFeatures, extract_basic_features
from osu_skill_lab.analysis.models import DifficultySettings, ParserLimits
from osu_skill_lab.analysis.parser import PARSER_VERSION, BeatmapParseError, parse_osu


@dataclass(frozen=True, slots=True)
class InputMetadata:
    title: str
    artist: str
    creator: str
    version: str
    beatmap_id: int | None
    beatmap_set_id: int | None


@dataclass(frozen=True, slots=True)
class PreparedAnalysis:
    source_sha256: bytes
    source_md5: bytes
    byte_size: int
    format_version: int
    metadata: InputMetadata
    difficulty: DifficultySettings
    stack_leniency: float
    parser_version: str
    algorithm_version: str
    configuration: dict[str, object]
    configuration_sha256: bytes
    features: BasicFeatures
    engine_difficulty: DifficultySnapshot | None = None
    segment_snapshot: SegmentSnapshot | None = None
    prediction: Prediction | None = None


@dataclass(frozen=True, slots=True)
class PreparationFailure:
    code: str
    message: str
    section: str | None = None
    line_number: int | None = None


def analysis_configuration() -> tuple[dict[str, object], bytes]:
    configuration: dict[str, object] = {
        "ruleset": 0,
        "mods": [],
        "coordinate_space": "raw",
        "parser_limits": asdict(ParserLimits()),
    }
    canonical = json.dumps(configuration, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return configuration, hashlib.sha256(canonical.encode("utf-8")).digest()


def pipeline_identity() -> tuple[str, str, bytes]:
    return ALGORITHM_VERSION, PARSER_VERSION, analysis_configuration()[1]


def full_pipeline_identity(
    include_segments: bool = False, *, legacy: bool = False, classifier: bool = True
) -> tuple[str, str, bytes]:
    config: dict[str, object] = {
        "basic_configuration_sha256": analysis_configuration()[1].hex(),
        "basic_algorithm_version": ALGORITHM_VERSION,
        "difficulty": asdict(DIFFICULTY_CONFIGURATION),
    }
    if classifier:
        config["classifier"] = MODEL_ID
    if include_segments:
        from osu_skill_lab.application.segment_preparation import segment_configuration

        config["segments"] = segment_configuration(legacy)
    return (
        ("basic-difficulty-segments/1" if legacy else "basic-difficulty-segments/10")
        if include_segments
        else "basic-and-difficulty/1",
        PARSER_VERSION,
        canonical_sha256(config),
    )


def prepare_analysis(
    data: bytes,
    include_difficulty: bool = False,
    segment_reference_dll: Path | None = None,
    legacy_segments: bool = False,
) -> PreparedAnalysis | PreparationFailure:
    """Snapshot bytes are temporary; neither bytes nor parsed object arrays are returned."""
    try:
        limits = ParserLimits()
        beatmap = parse_osu(data, limits=limits)
    except BeatmapParseError as exc:
        # Return a pickle-safe value: the exception constructor is not pickle-compatible.
        return PreparationFailure(exc.code, exc.message, exc.section, exc.line_number)
    for name, maximum in (("title", 512), ("artist", 512), ("creator", 256), ("version", 512)):
        value = getattr(beatmap.metadata, name)
        if "\x00" in value:
            return PreparationFailure(
                "invalid_metadata", f"Metadata {name} contains a NUL character", section="Metadata"
            )
        if len(value) > maximum:
            return PreparationFailure(
                "metadata_too_long", f"Metadata {name} exceeds {maximum} characters"
            )
    configuration, configuration_sha256 = analysis_configuration()
    engine_difficulty = None
    if include_difficulty:
        from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty

        engine_difficulty = calculate_difficulty(data, beatmap)
    segment_snapshot = None
    if segment_reference_dll is not None:
        from osu_skill_lab.application.segment_preparation import prepare_segments

        segment_snapshot = prepare_segments(
            data, beatmap, segment_reference_dll, legacy_segments, difficulty=engine_difficulty
        )
    return PreparedAnalysis(
        bytes.fromhex(beatmap.source_sha256),
        hashlib.md5(data, usedforsecurity=False).digest(),
        len(data),
        beatmap.format_version,
        InputMetadata(
            beatmap.metadata.title,
            beatmap.metadata.artist,
            beatmap.metadata.creator,
            beatmap.metadata.version,
            beatmap.metadata.beatmap_id,
            beatmap.metadata.beatmap_set_id,
        ),
        beatmap.difficulty,
        beatmap.stack_leniency,
        beatmap.parser_version,
        ALGORITHM_VERSION,
        configuration,
        configuration_sha256,
        extract_basic_features(beatmap),
        engine_difficulty,
        segment_snapshot,
        predict(beatmap) if include_difficulty else None,
    )
