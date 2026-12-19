"""Offline calculator for a pinned, independently built official .NET engine."""

import json
import subprocess
import time
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from math import isclose, isfinite
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from osu_skill_lab.analysis.difficulty import (
    DifficultyConfiguration,
    DifficultySnapshot,
    DifficultyValues,
    difficulty_identity,
)
from osu_skill_lab.analysis.models import HitCircle, ParsedBeatmap, Slider
from osu_skill_lab.analysis.performance import (
    PERFORMANCE_VERSION,
    PerformanceSnapshot,
    PerformanceValues,
    ScoreScenario,
    performance_identity,
)
from osu_skill_lab.analysis.playback import NOMOD, PlaybackContext
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty

PACKAGE_VERSION = "2026.1204.0"
UPSTREAM_REVISION = "95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc"
CALCULATOR_VERSION = 20260706
OFFICIAL_CONFIGURATION = DifficultyConfiguration(
    provider="ppy.osu.Game.Rulesets.Osu",
    binding_version="official-current/1",
    engine_version=PACKAGE_VERSION,
    engine_revision=UPSTREAM_REVISION,
    upstream_revision=UPSTREAM_REVISION,
    adapter_version="official-dotnet/1",
    schema_version="osu-difficulty/2",
    decoder_version=f"ppy.osu.Game/{PACKAGE_VERSION}",
    reading_supported=True,
)


@dataclass(frozen=True, slots=True)
class ReferenceObject:
    kind: Literal["circle", "slider", "spinner"]
    time_ms: float


@dataclass(frozen=True, slots=True)
class ObjectStrain:
    target_index: int
    time_ms: float
    aim: float
    aim_without_sliders: float
    speed: float
    reading: float


@dataclass(frozen=True, slots=True)
class _PerformanceOutput(PerformanceValues):
    scenario: ScoreScenario
    accuracy: float
    maximum_great: int
    maximum_large_ticks: int
    maximum_slider_tails: int


@dataclass(frozen=True, slots=True)
class OfficialReport:
    difficulty: DifficultySnapshot
    performance: PerformanceSnapshot | None
    strains: tuple[ObjectStrain, ...] | None


def _performance(
    raw: object, snapshot: DifficultySnapshot, requested: ScoreScenario | None, perfect: bool
) -> PerformanceSnapshot:
    value = TypeAdapter(_PerformanceOutput).validate_python(raw)
    stats = value.scenario
    if (
        snapshot.values is None
        or stats.max_combo > snapshot.values.max_combo
        or stats.great + stats.ok + stats.meh + stats.miss != value.maximum_great
        or stats.large_tick_hit + stats.large_tick_miss != value.maximum_large_ticks
        or stats.slider_tail_hit > value.maximum_slider_tails
        or not 0 <= value.accuracy <= 1
        or (requested is not None and stats != requested)
        or (perfect and (value.accuracy != 1 or stats.max_combo != snapshot.values.max_combo))
    ):
        raise ValueError("Official score scenario mismatch")
    values = PerformanceValues(
        **{field.name: getattr(value, field.name) for field in fields(PerformanceValues)}
    )
    if not all(isfinite(x) and x >= 0 for x in asdict(values).values()):
        raise ValueError("Invalid official performance values")
    return PerformanceSnapshot(
        performance_identity(snapshot.identity_sha256, stats),
        snapshot.identity_sha256,
        PERFORMANCE_VERSION,
        stats,
        value.accuracy,
        value.maximum_great,
        value.maximum_large_ticks,
        value.maximum_slider_tails,
        values,
        snapshot.computed_at,
    )


def calculate_official(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    *,
    dotnet: str = "dotnet",
    playback: PlaybackContext = NOMOD,
    include_strains: bool = False,
    score: ScoreScenario | None = None,
    perfect_score: bool = False,
) -> OfficialReport:
    if score is not None and perfect_score:
        raise ValueError("Select exactly one score scenario")
    # Reuse the validated resource envelope and cross-decoder identity checks.
    native = calculate_difficulty(data, beatmap)
    if native.status != "complete" and native.error_code != "engine_empty_map":
        raise ValueError(native.error_code or "engine_unavailable")
    start = time.perf_counter()
    command = [
        dotnet,
        str(reference_dll.resolve(strict=True)),
        "--mods",
        str(playback.mods),
        "--rate",
        str(playback.clock_rate),
    ]
    if include_strains:
        command.append("--strains")
    if perfect_score:
        command.append("--perfect-score")
    if score is not None:
        command.extend(["--score-json", json.dumps(asdict(score), separators=(",", ":"))])
    try:
        proc = subprocess.run(command, input=data, capture_output=True, check=True, timeout=60)
        raw = json.loads(proc.stdout)
        if (
            raw["schema"] != "official-current/1"
            or raw["sha256"] != beatmap.source_sha256
            or raw["version"] != CALCULATOR_VERSION
            or raw["upstream_revision"] != UPSTREAM_REVISION
            or raw["package_version"] != PACKAGE_VERSION
            or raw["mods"] != playback.mods
            or not isclose(raw["clock_rate"], playback.clock_rate, abs_tol=1e-9)
        ):
            raise ValueError("Official calculator identity mismatch")
        objects = TypeAdapter(tuple[ReferenceObject, ...]).validate_python(raw["objects"])
        if len(objects) != len(beatmap.hit_objects):
            raise ValueError("Official object count mismatch")
        for obj, original in zip(objects, beatmap.hit_objects, strict=True):
            expected = (
                "circle"
                if isinstance(original, HitCircle)
                else "slider"
                if isinstance(original, Slider)
                else "spinner"
            )
            if obj.kind != expected or obj.time_ms != original.start_time_ms:
                raise ValueError("Official object alignment mismatch")

        values = TypeAdapter(DifficultyValues).validate_python(raw["difficulty"])
        if (
            values.reading_difficulty is None
            or not all(isfinite(x) and x >= 0 for x in asdict(values).values() if x is not None)
            or values.max_combo > 2**31 - 1
        ):
            raise ValueError("Invalid official difficulty values")
        configuration = replace(
            OFFICIAL_CONFIGURATION, mods=playback.mods, clock_rate=playback.clock_rate
        )
        snapshot = DifficultySnapshot(
            difficulty_identity(beatmap.source_sha256, beatmap.parser_version, configuration),
            beatmap.parser_version,
            configuration,
            "complete",
            None,
            values,
            (time.perf_counter() - start) * 1000,
            datetime.now(UTC),
        )
        strains = None
        if include_strains:
            strains = TypeAdapter(tuple[ObjectStrain, ...]).validate_python(raw["strains"])
            if len(strains) != max(0, len(objects) - 1):
                raise ValueError("Official strain count mismatch")
            for index, row in enumerate(strains, start=1):
                if (
                    row.target_index != index
                    or row.time_ms != objects[index].time_ms
                    or not all(
                        isfinite(x) and x >= 0
                        for x in (row.aim, row.aim_without_sliders, row.speed, row.reading)
                    )
                ):
                    raise ValueError("Official strain alignment mismatch")
        performance = None
        if score is not None or perfect_score:
            if raw["score_error"] is not None:
                raise ValueError(str(raw["score_error"]))
            performance = _performance(raw["performance"], snapshot, score, perfect_score)
        return OfficialReport(snapshot, performance, strains)
    except (OSError, KeyError, TypeError, ValidationError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Official calculator unavailable ({type(exc).__name__})") from None
