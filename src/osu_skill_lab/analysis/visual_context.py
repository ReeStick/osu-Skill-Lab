"""Scheduled head visibility and geometric overlap for NoMod gameplay."""

from bisect import bisect_left
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import pairwise
from math import acos, hypot, isfinite, pi, sqrt
from typing import Literal

from osu_skill_lab.analysis.gameplay import Distribution, distribution
from osu_skill_lab.analysis.geometry import EffectiveObject, validate_effective_objects
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.playback import HD, NOMOD, PlaybackContext
from osu_skill_lab.analysis.time_range import TimeRange

VERSION = "visual-head-context/2"
REFERENCE_SCHEMA = "official-visual/2"
MAX_PAIR_CHECKS = 5_000_000


@dataclass(frozen=True, slots=True)
class VisualObject(EffectiveObject):
    preempt_ms: float
    fade_in_ms: float
    stack_height: int
    slider_end_ms: float | None = None
    slider_path: tuple[tuple[float, float], ...] | None = None
    end_x: float | None = None
    end_y: float | None = None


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
    scheduled_other_slider_traces: int
    active_other_slider_traces: int
    overlapping_slider_traces: int
    overlapping_slider_tails: int
    nearest_slider_trace_spacing_radii: float | None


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
    scheduled_other_slider_traces: Distribution
    active_other_slider_traces: Distribution
    overlapping_slider_traces: Distribution
    overlapping_slider_tails: Distribution
    nearest_slider_trace_spacing_radii: Distribution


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
    trace_segment_checks: int
    summary: VisualSummary
    heads: tuple[HeadContext, ...]


def _opacity(obj: VisualObject, time: float, hidden: bool) -> float:
    # NoMod scheduled visibility model from the pinned OsuDifficultyHitObject.
    elapsed = time - (obj.time_ms - obj.preempt_ms)
    fade_in = min(1.0, max(0.0, elapsed / obj.fade_in_ms))
    if hidden:
        fade_out = min(1.0, max(0.0, (elapsed - obj.fade_in_ms) / (0.3 * obj.preempt_ms)))
        return min(fade_in, 1 - fade_out)
    return fade_in


def _trace_distance(anchor: VisualObject, path: tuple[tuple[float, float], ...]) -> float:
    nearest = hypot(anchor.x - path[0][0], anchor.y - path[0][1])
    for (x1, y1), (x2, y2) in pairwise(path):
        dx, dy = x2 - x1, y2 - y1
        length_squared = dx * dx + dy * dy
        if length_squared == 0:
            continue
        u = min(1.0, max(0.0, ((anchor.x - x1) * dx + (anchor.y - y1) * dy) / length_squared))
        nearest = min(nearest, hypot(anchor.x - (x1 + u * dx), anchor.y - (y1 + u * dy)))
    return nearest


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
        scheduled_other_slider_traces=distribution(
            [h.scheduled_other_slider_traces for h in heads]
        ),
        active_other_slider_traces=distribution([h.active_other_slider_traces for h in heads]),
        overlapping_slider_traces=distribution([h.overlapping_slider_traces for h in heads]),
        overlapping_slider_tails=distribution([h.overlapping_slider_tails for h in heads]),
        nearest_slider_trace_spacing_radii=distribution(
            [h.nearest_slider_trace_spacing_radii for h in heads]
        ),
    )


def _measure_head(
    index: int,
    anchor: VisualObject,
    candidates: list[tuple[int, VisualObject]],
    slider_traces: list[VisualObject],
    playback: PlaybackContext,
) -> HeadContext:
    visible = fully_visible = simultaneous = overlapping = coincident = 0
    opacity_sum = overlap_opacity_sum = maximum_overlap = 0.0
    nearest: float | None = None
    nearest_overlap_time: float | None = None
    for other_index, other in candidates:
        if other_index == index:
            continue
        opacity = _opacity(other, anchor.time_ms, bool(playback.mods & HD))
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
    overlapping_traces = overlapping_tails = 0
    nearest_trace: float | None = None
    for slider in slider_traces:
        assert (
            slider.slider_path is not None and slider.end_x is not None and slider.end_y is not None
        )
        distance = _trace_distance(anchor, slider.slider_path)
        spacing = distance / anchor.radius
        nearest_trace = spacing if nearest_trace is None else min(nearest_trace, spacing)
        overlapping_traces += distance < anchor.radius + slider.radius
        overlapping_tails += (
            hypot(anchor.x - slider.end_x, anchor.y - slider.end_y) < anchor.radius + slider.radius
        )
    assert anchor.kind != "spinner"
    return HeadContext(
        object_index=index,
        time_ms=anchor.time_ms,
        kind=anchor.kind,
        preempt_ms=anchor.preempt_ms / playback.clock_rate,
        fade_in_ms=anchor.fade_in_ms / playback.clock_rate,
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
        nearest_overlapping_onset_delta_ms=(
            nearest_overlap_time / playback.clock_rate if nearest_overlap_time is not None else None
        ),
        scheduled_other_slider_traces=len(slider_traces),
        active_other_slider_traces=sum(s.time_ms <= anchor.time_ms for s in slider_traces),
        overlapping_slider_traces=overlapping_traces,
        overlapping_slider_tails=overlapping_tails,
        nearest_slider_trace_spacing_radii=nearest_trace,
    )


def measure_visual_context(
    beatmap: ParsedBeatmap,
    effective: tuple[VisualObject, ...],
    anchor_range: TimeRange | None,
    *,
    upstream_revision: str,
    package_version: str,
    playback: PlaybackContext = NOMOD,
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
    slider_starts: list[tuple[float, int, VisualObject]] = []
    for index, obj in heads:
        if obj.kind != "slider":
            continue
        if (
            obj.slider_end_ms is None
            or obj.slider_end_ms < obj.time_ms
            or obj.end_x is None
            or obj.end_y is None
            or not obj.slider_path
            or not all(isfinite(x) for x in (obj.slider_end_ms, obj.end_x, obj.end_y))
            or not all(isfinite(x) and isfinite(y) for x, y in obj.slider_path)
        ):
            raise ValueError("Invalid reference slider trace")
        slider_starts.append((obj.time_ms - obj.preempt_ms, index, obj))
    slider_starts.sort(key=lambda item: (item[0], item[1]))
    active_sliders: dict[int, VisualObject] = {}
    slider_ends: list[tuple[float, int]] = []
    next_slider = 0
    times = [obj.time_ms for _, obj in heads]
    max_preempt = max((obj.preempt_ms for _, obj in heads), default=0.0)
    first = bisect_left(times, anchor_range.start_ms) if anchor_range else 0
    last = bisect_left(times, anchor_range.end_ms) if anchor_range else len(heads)
    contexts: list[HeadContext] = []
    pair_checks = 0
    trace_checks = 0
    for index, anchor in heads[first:last]:
        begin = bisect_left(times, anchor.time_ms)
        end = bisect_left(times, anchor.time_ms + max_preempt)
        pair_checks += end - begin - 1
        if pair_checks > MAX_PAIR_CHECKS:
            raise ValueError("Visual pair budget exceeded; narrow the anchor range")
        while next_slider < len(slider_starts) and slider_starts[next_slider][0] < anchor.time_ms:
            _, slider_index, slider = slider_starts[next_slider]
            assert slider.slider_end_ms is not None
            active_sliders[slider_index] = slider
            heappush(slider_ends, (slider.slider_end_ms, slider_index))
            next_slider += 1
        while slider_ends and slider_ends[0][0] < anchor.time_ms:
            _, expired = heappop(slider_ends)
            del active_sliders[expired]
        traces = [slider for i, slider in active_sliders.items() if i != index]
        trace_checks += sum(len(s.slider_path or ()) for s in traces)
        if trace_checks > MAX_PAIR_CHECKS:
            raise ValueError("Visual trace budget exceeded; narrow the anchor range")
        contexts.append(_measure_head(index, anchor, heads[begin:end], traces, playback))
    rows = tuple(contexts)
    return VisualReport(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        algorithm_version=VERSION,
        reference_schema=REFERENCE_SCHEMA,
        geometry_upstream_revision=upstream_revision,
        geometry_package_version=package_version,
        mods=playback.mods,
        clock_rate=playback.clock_rate,
        anchor_range=anchor_range,
        total_map_objects=len(effective),
        total_map_heads=len(heads),
        pair_checks=pair_checks,
        trace_segment_checks=trace_checks,
        summary=summarize_visual(rows),
        heads=rows,
    )
