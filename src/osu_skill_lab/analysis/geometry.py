"""Local circle-run measurements using externally decoded gameplay geometry."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import atan2, hypot, isfinite
from statistics import median
from typing import Literal

from osu_skill_lab.analysis.models import HitCircle, ParsedBeatmap, Slider
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE, MIN_SERIES_NOTES, regular_circle_runs

GEOMETRY_VERSION = "effective-circle-runs/1"


@dataclass(frozen=True, slots=True)
class EffectiveObject:
    kind: Literal["circle", "slider", "spinner"]
    time_ms: float
    x: float
    y: float
    radius: float


@dataclass(frozen=True, slots=True)
class GeometryQuery:
    min_notes: int = MIN_SERIES_NOTES
    min_transitions_per_second: float = 0.0
    min_median_spacing_radii: float = 0.0
    min_wide_fraction: float = 0.0
    wide_spacing_radii: float = 2.0

    def __post_init__(self) -> None:
        if self.min_notes < MIN_SERIES_NOTES or not 0 <= self.min_wide_fraction <= 1:
            raise ValueError("Invalid run query")
        if not all(
            isfinite(x) and x >= 0
            for x in (
                self.min_transitions_per_second,
                self.min_median_spacing_radii,
                self.wide_spacing_radii,
            )
        ):
            raise ValueError("Invalid run query")


@dataclass(frozen=True, slots=True)
class GeometryRun:
    start_ms: float
    end_ms: float
    note_count: int
    duration_ms: float
    transitions_per_second: float
    median_spacing_radii: float
    max_spacing_radii: float
    wide_fraction: float
    median_turn_radians: float | None
    max_turn_radians: float | None
    measured_turns: int

    def matches(self, query: GeometryQuery) -> bool:
        return (
            self.note_count >= query.min_notes
            and self.transitions_per_second >= query.min_transitions_per_second
            and self.median_spacing_radii >= query.min_median_spacing_radii
            and self.wide_fraction >= query.min_wide_fraction
        )


@dataclass(frozen=True, slots=True)
class GeometryReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    geometry_upstream_revision: str
    geometry_package_version: str
    clock_rate: float
    mods: int
    interval_relative_tolerance: float
    query: GeometryQuery
    total_objects: int
    total_circles: int
    eligible_circle_transitions: int
    covered_circle_transitions: int
    series_count: int
    runs: tuple[GeometryRun, ...]


def validate_effective_objects(
    beatmap: ParsedBeatmap,
    effective: Sequence[EffectiveObject],
) -> None:
    if len(beatmap.hit_objects) != len(effective):
        raise ValueError("Effective object count differs from the selective parser")
    for raw, obj in zip(beatmap.hit_objects, effective, strict=True):
        expected = (
            "circle"
            if isinstance(raw, HitCircle)
            else "slider"
            if isinstance(raw, Slider)
            else "spinner"
        )
        if (
            obj.kind != expected
            or obj.time_ms != raw.start_time_ms
            or not all(isfinite(x) for x in (obj.x, obj.y, obj.radius))
            or obj.radius <= 0
        ):
            raise ValueError("Effective object ordering or geometry mismatch")


def effective_circle_runs(
    beatmap: ParsedBeatmap,
    effective: tuple[EffectiveObject, ...],
) -> Iterator[list[EffectiveObject]]:
    validate_effective_objects(beatmap, effective)
    positions = {id(raw): obj for raw, obj in zip(beatmap.hit_objects, effective, strict=True)}
    for raw_run in regular_circle_runs(beatmap):
        yield [positions[id(circle)] for circle in raw_run]


def spacing_and_turns(points: Sequence[EffectiveObject]) -> tuple[list[float], list[float]]:
    vectors = [(b.x - a.x, b.y - a.y) for a, b in pairwise(points)]
    spacing = [hypot(dx, dy) / a.radius for (dx, dy), a in zip(vectors, points[:-1], strict=True)]
    turns = [
        abs(turn) for a, b in pairwise(vectors) if (turn := signed_turn_radians(a, b)) is not None
    ]
    return spacing, turns


def signed_turn_radians(a: tuple[float, float], b: tuple[float, float]) -> float | None:
    ax, ay = a
    bx, by = b
    if not (ax or ay) or not (bx or by):
        return None
    cross = ax * by - ay * bx
    dot = ax * bx + ay * by
    # Canonicalize exact reversals: they have no clockwise/counterclockwise distinction.
    return atan2(0.0 if cross == 0 else cross, dot)


def measure_effective_runs(
    beatmap: ParsedBeatmap,
    effective: tuple[EffectiveObject, ...],
    query: GeometryQuery,
    *,
    upstream_revision: str,
    package_version: str,
) -> GeometryReport:
    runs: list[GeometryRun] = []
    covered = 0
    for points in effective_circle_runs(beatmap, effective):
        spacing, turns = spacing_and_turns(points)
        duration = points[-1].time_ms - points[0].time_ms
        rate = 1000 * (len(points) - 1) / duration
        if not isfinite(rate) or not all(isfinite(x) for x in spacing):
            raise ValueError("Non-finite geometry measurement")
        run = GeometryRun(
            points[0].time_ms,
            points[-1].time_ms,
            len(points),
            duration,
            rate,
            median(spacing),
            max(spacing),
            sum(x >= query.wide_spacing_radii for x in spacing) / len(spacing),
            median(turns) if turns else None,
            max(turns) if turns else None,
            len(turns),
        )
        runs.append(run)
        covered += len(points) - 1
    return GeometryReport(
        beatmap.source_sha256,
        beatmap.parser_version,
        GEOMETRY_VERSION,
        upstream_revision,
        package_version,
        1.0,
        0,
        ANCHOR_TOLERANCE,
        query,
        len(effective),
        sum(obj.kind == "circle" for obj in effective),
        sum(a.kind == b.kind == "circle" and b.time_ms > a.time_ms for a, b in pairwise(effective)),
        covered,
        len(runs),
        tuple(run for run in runs if run.matches(query)),
    )
