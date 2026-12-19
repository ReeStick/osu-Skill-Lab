"""Exploratory NoMod circle pattern candidates with localized evidence."""

from dataclasses import dataclass
from itertools import chain, pairwise
from math import degrees
from statistics import median
from typing import Literal

from osu_skill_lab.analysis.geometry import (
    EffectiveObject,
    effective_circle_runs,
    spacing_and_turns,
)
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE, INTERVAL_VERSION

VERSION = "circle-window-candidates/1"
Candidate = Literal["jump", "stream", "spaced_stream"]


@dataclass(frozen=True, slots=True)
class WindowRule:
    window_notes: int = 5
    min_stream_notes: int = 10
    jump_min_rate: float = 5
    stream_min_rate: float = 8
    separated_radii: float = 2
    long_step_radii: float = 5
    jump_min_long_fraction: float = 0.75
    jump_min_median_turn_deg: float = 60
    stream_max_long_fraction: float = 0.25
    stream_max_median_turn_deg: float = 60
    sharp_turn_deg: float = 90
    stream_max_sharp_fraction: float = 1 / 3
    spaced_min_separated_fraction: float = 0.75


RULE = WindowRule()


@dataclass(frozen=True, slots=True)
class WindowShape:
    transitions_per_second: float
    median_spacing_radii: float
    separated_fraction: float
    long_step_fraction: float
    measured_turns: int
    median_turn_deg: float | None
    sharp_turn_fraction: float | None


@dataclass(frozen=True, slots=True)
class CandidateSpan:
    candidate: Candidate
    start_ms: float
    end_ms: float
    note_count: int
    supporting_windows: int
    shape: WindowShape


@dataclass(frozen=True, slots=True)
class WindowReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    interval_version: str
    interval_relative_tolerance: float
    geometry_upstream_revision: str
    geometry_package_version: str
    mods: int
    clock_rate: float
    rule: WindowRule
    total_objects: int
    total_circles: int
    eligible_circle_transitions: int
    examined_circle_transitions: int
    examined_windows: int
    spans: tuple[CandidateSpan, ...]


def _shape(points: list[EffectiveObject]) -> WindowShape:
    spacing, turns = spacing_and_turns(points)
    angles = [degrees(turn) for turn in turns]
    return WindowShape(
        transitions_per_second=1000 * len(spacing) / (points[-1].time_ms - points[0].time_ms),
        median_spacing_radii=median(spacing),
        separated_fraction=sum(x >= RULE.separated_radii for x in spacing) / len(spacing),
        long_step_fraction=sum(x >= RULE.long_step_radii for x in spacing) / len(spacing),
        measured_turns=len(angles),
        median_turn_deg=median(angles) if angles else None,
        sharp_turn_fraction=sum(a >= RULE.sharp_turn_deg for a in angles) / len(angles)
        if angles
        else None,
    )


def _candidates(shape: WindowShape) -> tuple[Candidate, ...]:
    if (
        shape.measured_turns != RULE.window_notes - 2
        or shape.median_turn_deg is None
        or shape.sharp_turn_fraction is None
    ):
        return ()
    if (
        shape.transitions_per_second >= RULE.jump_min_rate
        and shape.long_step_fraction >= RULE.jump_min_long_fraction
        and shape.median_turn_deg >= RULE.jump_min_median_turn_deg
    ):
        return ("jump",)
    if (
        shape.transitions_per_second >= RULE.stream_min_rate
        and shape.long_step_fraction <= RULE.stream_max_long_fraction
        and shape.median_turn_deg <= RULE.stream_max_median_turn_deg
        and shape.sharp_turn_fraction <= RULE.stream_max_sharp_fraction
    ):
        if shape.separated_fraction >= RULE.spaced_min_separated_fraction:
            return ("stream", "spaced_stream")
        return ("stream",)
    return ()


def _collect_spans(
    points: list[EffectiveObject], windows: list[tuple[Candidate, ...]], candidate: Candidate
) -> list[CandidateSpan]:
    spans: list[CandidateSpan] = []
    start: int | None = None
    for stop, labels in enumerate(chain(windows, [()])):
        if candidate in labels:
            if start is None:
                start = stop
        elif start is not None:
            end = stop + RULE.window_notes - 1  # Exclusive object index.
            if candidate == "jump" or end - start >= RULE.min_stream_notes:
                points_in_span = points[start:end]
                spans.append(
                    CandidateSpan(
                        candidate,
                        points[start].time_ms,
                        points[end - 1].time_ms,
                        end - start,
                        stop - start,
                        _shape(points_in_span),
                    )
                )
            start = None
    return spans


def measure_circle_windows(
    beatmap: ParsedBeatmap,
    effective: tuple[EffectiveObject, ...],
    *,
    upstream_revision: str,
    package_version: str,
) -> WindowReport:
    spans: list[CandidateSpan] = []
    examined_windows = examined_transitions = 0
    kinds: tuple[Candidate, ...] = ("jump", "stream", "spaced_stream")
    for points in effective_circle_runs(beatmap, effective):
        windows = [
            _candidates(_shape(points[i : i + RULE.window_notes]))
            for i in range(len(points) - RULE.window_notes + 1)
        ]
        if windows:
            examined_windows += len(windows)
            examined_transitions += len(points) - 1
            for kind in kinds:
                spans.extend(_collect_spans(points, windows, kind))
    return WindowReport(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        algorithm_version=VERSION,
        interval_version=INTERVAL_VERSION,
        interval_relative_tolerance=ANCHOR_TOLERANCE,
        geometry_upstream_revision=upstream_revision,
        geometry_package_version=package_version,
        mods=0,
        clock_rate=1.0,
        rule=RULE,
        total_objects=len(effective),
        total_circles=sum(obj.kind == "circle" for obj in effective),
        eligible_circle_transitions=sum(
            a.kind == b.kind == "circle" and b.time_ms > a.time_ms for a, b in pairwise(effective)
        ),
        examined_circle_transitions=examined_transitions,
        examined_windows=examined_windows,
        spans=tuple(sorted(spans, key=lambda span: (span.start_ms, span.end_ms, span.candidate))),
    )
