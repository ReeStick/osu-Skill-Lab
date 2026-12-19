"""Scheduled head visibility and geometric overlap for NoMod gameplay."""

from bisect import bisect_left
from dataclasses import dataclass
from math import acos, hypot, isfinite, pi, sqrt
from typing import Literal

from osu_skill_lab.analysis.gameplay import Distribution, distribution
from osu_skill_lab.analysis.geometry import EffectiveObject, validate_effective_objects
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.time_range import TimeRange

VERSION = "visual-head-context/1"
REFERENCE_SCHEMA = "official-visual/1"
MAX_PAIR_CHECKS = 5_000_000


@dataclass(frozen=True, slots=True)
class VisualObject(EffectiveObject):
    preempt_ms: float
    fade_in_ms: float
    stack_height: int


@dataclass(frozen=True, slots=True)
class HeadContext:
    object_index: int
    time_ms: float
    kind: Literal["circle", "slider"]
    preempt_ms: float
    fade_in_ms: float
    stack_height: int
    visible_other_heads: int
    fully_visible_other_heads: int
    visible_opacity_sum: float
    simultaneous_other_heads: int
    overlapping_other_heads: int
    coincident_other_heads: int
    overlapping_opacity_sum: float
    maximum_individual_overlap_fraction: float
    nearest_visible_spacing_radii: float | None
    nearest_overlapping_onset_delta_ms: float | None


@dataclass(frozen=True, slots=True)
class VisualSummary:
    anchors: int
    visible_other_heads: Distribution
    fully_visible_other_heads: Distribution
    visible_opacity_sum: Distribution
    simultaneous_other_heads: Distribution
    overlapping_other_heads: Distribution
    coincident_other_heads: Distribution
    overlapping_opacity_sum: Distribution
    maximum_individual_overlap_fraction: Distribution
    nearest_visible_spacing_radii: Distribution
    nearest_overlapping_onset_delta_ms: Distribution
    stacked_heads: int


@dataclass(frozen=True, slots=True)
class VisualReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    reference_schema: str
    geometry_upstream_revision: str
    geometry_package_version: str
    mods: int
    clock_rate: float
    anchor_range: TimeRange | None
    total_map_objects: int
    total_map_heads: int
    pair_checks: int
    summary: VisualSummary
    heads: tuple[HeadContext, ...]


def _opacity(obj: VisualObject, time: float) -> float:
    # NoMod scheduled visibility model from the pinned OsuDifficultyHitObject.
    return min(1.0, max(0.0, (time - (obj.time_ms - obj.preempt_ms)) / obj.fade_in_ms))


def _overlap_fraction(distance: float, own_radius: float, other_radius: float) -> float:
    """Intersection of ideal circular heads divided by the anchor disk area."""
    if distance >= own_radius + other_radius:
        return 0.0
    if distance <= abs(own_radius - other_radius):
        return min(1.0, (other_radius / own_radius) ** 2)
    a2, b2, d2 = own_radius**2, other_radius**2, distance**2
    a = min(1.0, max(-1.0, (d2 + a2 - b2) / (2 * distance * own_radius)))
    b = min(1.0, max(-1.0, (d2 + b2 - a2) / (2 * distance * other_radius)))
    triangle = (
        (-distance + own_radius + other_radius)
        * (distance + own_radius - other_radius)
        * (distance - own_radius + other_radius)
        * (distance + own_radius + other_radius)
    )
    intersection = a2 * acos(a) + b2 * acos(b) - 0.5 * sqrt(max(0, triangle))
    return min(1.0, max(0.0, intersection / (pi * a2)))


def summarize_visual(heads: tuple[HeadContext, ...]) -> VisualSummary:
    return VisualSummary(
        anchors=len(heads),
        visible_other_heads=distribution([h.visible_other_heads for h in heads]),
        fully_visible_other_heads=distribution([h.fully_visible_other_heads for h in heads]),
        visible_opacity_sum=distribution([h.visible_opacity_sum for h in heads]),
        simultaneous_other_heads=distribution([h.simultaneous_other_heads for h in heads]),
        overlapping_other_heads=distribution([h.overlapping_other_heads for h in heads]),
        coincident_other_heads=distribution([h.coincident_other_heads for h in heads]),
        overlapping_opacity_sum=distribution([h.overlapping_opacity_sum for h in heads]),
        maximum_individual_overlap_fraction=distribution(
            [h.maximum_individual_overlap_fraction for h in heads]
        ),
        nearest_visible_spacing_radii=distribution(
            [h.nearest_visible_spacing_radii for h in heads]
        ),
        nearest_overlapping_onset_delta_ms=distribution(
            [h.nearest_overlapping_onset_delta_ms for h in heads]
        ),
        stacked_heads=sum(h.stack_height != 0 for h in heads),
    )


def _measure_head(
    index: int, anchor: VisualObject, candidates: list[tuple[int, VisualObject]]
) -> HeadContext:
    visible = fully_visible = simultaneous = overlapping = coincident = 0
    opacity_sum = overlap_opacity_sum = maximum_overlap = 0.0
    nearest: float | None = None
    nearest_overlap_time: float | None = None
    for other_index, other in candidates:
        if other_index == index:
            continue
        opacity = _opacity(other, anchor.time_ms)
        if opacity <= 0:
            continue
        visible += 1
        fully_visible += opacity == 1
        opacity_sum += opacity
        delta = other.time_ms - anchor.time_ms
        simultaneous += delta == 0
        distance = hypot(other.x - anchor.x, other.y - anchor.y)
        spacing = distance / anchor.radius
        nearest = spacing if nearest is None else min(nearest, spacing)
        if distance < anchor.radius + other.radius:
            overlapping += 1
            coincident += distance == 0
            overlap_opacity_sum += opacity
            maximum_overlap = max(
                maximum_overlap, _overlap_fraction(distance, anchor.radius, other.radius)
            )
            # Candidates are sorted by onset.
            if nearest_overlap_time is None:
                nearest_overlap_time = delta
    assert anchor.kind != "spinner"
    return HeadContext(
        object_index=index,
        time_ms=anchor.time_ms,
        kind=anchor.kind,
        preempt_ms=anchor.preempt_ms,
        fade_in_ms=anchor.fade_in_ms,
        stack_height=anchor.stack_height,
        visible_other_heads=visible,
        fully_visible_other_heads=fully_visible,
        visible_opacity_sum=opacity_sum,
        simultaneous_other_heads=simultaneous,
        overlapping_other_heads=overlapping,
        coincident_other_heads=coincident,
        overlapping_opacity_sum=overlap_opacity_sum,
        maximum_individual_overlap_fraction=maximum_overlap,
        nearest_visible_spacing_radii=nearest,
        nearest_overlapping_onset_delta_ms=nearest_overlap_time,
    )


def measure_visual_context(
    beatmap: ParsedBeatmap,
    effective: tuple[VisualObject, ...],
    anchor_range: TimeRange | None,
    *,
    upstream_revision: str,
    package_version: str,
) -> VisualReport:
    validate_effective_objects(beatmap, effective)
    heads = [(i, o) for i, o in enumerate(effective) if o.kind != "spinner"]
    if any(
        not (
            isfinite(obj.preempt_ms)
            and isfinite(obj.fade_in_ms)
            and obj.preempt_ms > 0
            and obj.fade_in_ms > 0
        )
        for _, obj in heads
    ):
        raise ValueError("Invalid reference visibility times")
    times = [obj.time_ms for _, obj in heads]
    max_preempt = max((obj.preempt_ms for _, obj in heads), default=0.0)
    first = bisect_left(times, anchor_range.start_ms) if anchor_range else 0
    last = bisect_left(times, anchor_range.end_ms) if anchor_range else len(heads)
    contexts: list[HeadContext] = []
    pair_checks = 0
    for index, anchor in heads[first:last]:
        begin = bisect_left(times, anchor.time_ms)
        end = bisect_left(times, anchor.time_ms + max_preempt)
        pair_checks += end - begin - 1
        if pair_checks > MAX_PAIR_CHECKS:
            raise ValueError("Visual pair budget exceeded; narrow the anchor range")
        contexts.append(_measure_head(index, anchor, heads[begin:end]))
    rows = tuple(contexts)
    return VisualReport(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        algorithm_version=VERSION,
        reference_schema=REFERENCE_SCHEMA,
        geometry_upstream_revision=upstream_revision,
        geometry_package_version=package_version,
        mods=0,
        clock_rate=1.0,
        anchor_range=anchor_range,
        total_map_objects=len(effective),
        total_map_heads=len(heads),
        pair_checks=pair_checks,
        summary=summarize_visual(rows),
        heads=rows,
    )
