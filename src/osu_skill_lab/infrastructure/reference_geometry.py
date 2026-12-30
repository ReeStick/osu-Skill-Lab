"""Offline adapter for the pinned official .NET research executable."""

import json
import subprocess
from math import isclose
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from osu_skill_lab.analysis.gameplay import (
    REFERENCE_SCHEMA,
    EngineMovement,
    GameplayObject,
    GameplayReport,
    measure_gameplay,
)
from osu_skill_lab.analysis.gameplay_segments import (
    SegmentQuery,
    SegmentReport,
    measure_segments,
)
from osu_skill_lab.analysis.geometry import (
    EffectiveObject,
    GeometryQuery,
    GeometryReport,
    measure_effective_runs,
)
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.pattern_candidates import PatternReport, measure_pattern_candidates
from osu_skill_lab.analysis.playback import NOMOD, PlaybackContext
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.analysis.visual_context import (
    REFERENCE_SCHEMA as VISUAL_REFERENCE_SCHEMA,
)
from osu_skill_lab.analysis.visual_context import (
    VisualObject,
    VisualReport,
    measure_visual_context,
)
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty

UPSTREAM_REVISION = "28c846b4d9366484792e27f4729cd1afa2cdeb66"
PACKAGE_VERSION = "2025.1013.0"


class ReferenceGeometryError(ValueError):
    pass


def _reference_report(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    *,
    gameplay: bool = False,
    visual: bool = False,
    playback: PlaybackContext = NOMOD,
) -> dict[str, object]:
    # Reuse the native envelope and decoding check before calling another decoder.
    difficulty = calculate_difficulty(data, beatmap)
    if difficulty.status != "complete" and difficulty.error_code != "engine_empty_map":
        raise ReferenceGeometryError(difficulty.error_code or "difficulty_unavailable")
    try:
        command = ["dotnet", str(reference_dll.resolve(strict=True))]
        if gameplay:
            command.append("--gameplay")
        if visual:
            command.append("--visual")
        if playback != NOMOD:
            command.extend(["--mods", str(playback.mods), "--rate", str(playback.clock_rate)])
        proc = subprocess.run(
            command,
            input=data,
            capture_output=True,
            check=True,
            timeout=60,
        )
        report: dict[str, object] = json.loads(proc.stdout)
        if (
            report["sha256"] != beatmap.source_sha256
            or report["version"] != 20250306
            or report["upstream_revision"] != UPSTREAM_REVISION
            or report["package_version"] != PACKAGE_VERSION
            or report["mods"] != playback.mods
            or not isinstance(report["clock_rate"], (int, float))
            or not isclose(report["clock_rate"], playback.clock_rate, abs_tol=1e-9)
        ):
            raise ReferenceGeometryError("reference_identity_mismatch")
        return report
    except ReferenceGeometryError:
        raise
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, ValidationError):
        raise ReferenceGeometryError("reference_geometry_unavailable") from None


def decode_reference_geometry(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path
) -> tuple[EffectiveObject, ...]:
    report = _reference_report(data, beatmap, reference_dll)
    try:
        return TypeAdapter(tuple[EffectiveObject, ...]).validate_python(report["geometry"])
    except (KeyError, ValidationError):
        raise ReferenceGeometryError("reference_geometry_unavailable") from None


def _decode_gameplay(
    report: dict[str, object],
) -> tuple[tuple[GameplayObject, ...], tuple[EngineMovement, ...]]:
    if report.get("gameplay_schema") != REFERENCE_SCHEMA:
        raise ReferenceGeometryError("reference_gameplay_schema_mismatch")
    try:
        objects = TypeAdapter(tuple[GameplayObject, ...]).validate_python(report["geometry"])
        preprocessing = TypeAdapter(tuple[EngineMovement, ...]).validate_python(
            report["preprocessing"]
        )
        return objects, preprocessing
    except (KeyError, ValueError):
        raise ReferenceGeometryError("reference_gameplay_unavailable") from None


def decode_gameplay(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, playback: PlaybackContext = NOMOD
) -> tuple[tuple[GameplayObject, ...], tuple[EngineMovement, ...]]:
    return _decode_gameplay(
        _reference_report(data, beatmap, reference_dll, gameplay=True, playback=playback)
    )


def inspect_gameplay(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, playback: PlaybackContext = NOMOD
) -> GameplayReport:
    objects, preprocessing = decode_gameplay(data, beatmap, reference_dll, playback)
    try:
        return measure_gameplay(
            beatmap,
            objects,
            preprocessing,
            upstream_revision=UPSTREAM_REVISION,
            package_version=PACKAGE_VERSION,
            playback=playback,
        )
    except ValueError:
        raise ReferenceGeometryError("reference_gameplay_unavailable") from None


def inspect_segments(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    query: SegmentQuery,
    *,
    include_visual: bool = False,
    playback: PlaybackContext = NOMOD,
) -> SegmentReport:
    report = _reference_report(
        data, beatmap, reference_dll, gameplay=True, visual=include_visual, playback=playback
    )
    objects, preprocessing = _decode_gameplay(report)
    return measure_segments(
        beatmap,
        objects,
        preprocessing,
        query,
        upstream_revision=UPSTREAM_REVISION,
        package_version=PACKAGE_VERSION,
        visual_objects=_decode_visual(report) if include_visual else None,
        playback=playback,
    )


def decode_skill_geometry(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path
) -> tuple[tuple[GameplayObject, ...], tuple[EngineMovement, ...], tuple[VisualObject, ...]]:
    report = _reference_report(data, beatmap, reference_dll, gameplay=True, visual=True)
    objects, preprocessing = _decode_gameplay(report)
    return objects, preprocessing, _decode_visual(report)


def inspect_catalogue(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    query: SegmentQuery,
    *,
    legacy: bool = False,
) -> tuple[SegmentReport, PatternReport]:
    reference = _reference_report(data, beatmap, reference_dll, gameplay=True, visual=True)
    objects, preprocessing = _decode_gameplay(reference)
    segments = measure_segments(
        beatmap,
        objects,
        preprocessing,
        query,
        upstream_revision=UPSTREAM_REVISION,
        package_version=PACKAGE_VERSION,
        visual_objects=_decode_visual(reference),
    )
    gameplay = measure_gameplay(
        beatmap,
        objects,
        preprocessing,
        upstream_revision=UPSTREAM_REVISION,
        package_version=PACKAGE_VERSION,
    )
    from osu_skill_lab.analysis.skill_patterns import catalogue_patterns

    detector = measure_pattern_candidates if legacy else catalogue_patterns
    return segments, detector(beatmap, gameplay)


def _decode_visual(report: dict[str, object]) -> tuple[VisualObject, ...]:
    if report.get("visual_schema") != VISUAL_REFERENCE_SCHEMA:
        raise ReferenceGeometryError("reference_visual_schema_mismatch")
    try:
        return TypeAdapter(tuple[VisualObject, ...]).validate_python(report["geometry"])
    except (KeyError, ValueError):
        raise ReferenceGeometryError("reference_visual_unavailable") from None


def inspect_visual(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    anchor_range: TimeRange | None,
    playback: PlaybackContext = NOMOD,
) -> VisualReport:
    objects = _decode_visual(
        _reference_report(data, beatmap, reference_dll, visual=True, playback=playback)
    )
    return measure_visual_context(
        beatmap,
        objects,
        anchor_range,
        upstream_revision=UPSTREAM_REVISION,
        package_version=PACKAGE_VERSION,
        playback=playback,
    )


def inspect_geometry(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, query: GeometryQuery
) -> GeometryReport:
    objects = decode_reference_geometry(data, beatmap, reference_dll)
    try:
        return measure_effective_runs(
            beatmap,
            objects,
            query,
            upstream_revision=UPSTREAM_REVISION,
            package_version=PACKAGE_VERSION,
        )
    except ValueError:
        raise ReferenceGeometryError("reference_geometry_unavailable") from None
