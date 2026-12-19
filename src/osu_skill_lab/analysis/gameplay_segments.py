"""Local, time-bounded aggregates of measured gameplay, without skill labels."""

from bisect import bisect_left
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from math import ceil, floor, isfinite

from osu_skill_lab.analysis.gameplay import (
    Distribution,
    EngineMovement,
    GameplayObject,
    GameplayReport,
    GameplaySummary,
    Transition,
    distribution,
    measure_gameplay,
    summarize_gameplay,
)
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.playback import NOMOD, PlaybackContext
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.analysis.visual_context import (
    VisualObject,
    VisualSummary,
    measure_visual_context,
    summarize_visual,
)

VERSION = "gameplay-segments/2"
MAX_WINDOWS = 10_000


@dataclass(frozen=True, slots=True)
class SegmentQuery:
    time_range: TimeRange | None = None
    window_ms: float | None = None
    step_ms: float | None = None
    load_half_life_ms: float = 1000.0

    def __post_init__(self) -> None:
        for value in (self.window_ms, self.step_ms):
            if value is not None and (not isfinite(value) or value < 1):
                raise ValueError("Window and step must be at least one millisecond")
        if self.step_ms is not None and self.window_ms is None:
            raise ValueError("A step requires a window")
        if not isfinite(self.load_half_life_ms) or self.load_half_life_ms < 1:
            raise ValueError("Load half-life must be at least one gameplay millisecond")


@dataclass(frozen=True, slots=True)
class LoadState:
    onset_mass: float
    movement_mass_radii: float


class _LoadHistory:
    """Exponentially decayed count and geometric movement impulses."""

    def __init__(
        self, objects: tuple[GameplayObject, ...], report: GameplayReport, half_life_file_ms: float
    ) -> None:
        self.half_life_file_ms = half_life_file_ms
        self.times = [obj.time_ms for obj in objects]
        self.states: list[LoadState] = []
        state = LoadState(0.0, 0.0)
        previous = objects[0].time_ms if objects else 0
        for i, obj in enumerate(objects):
            state = self._decay(state, obj.time_ms - previous)
            transition = report.transitions[i - 1] if i > 0 else None
            movement = (
                transition.tail_spacing_radii
                if transition is not None and transition.tail_gap_ms > 0
                else None
            )
            state = LoadState(
                state.onset_mass + (obj.kind != "spinner"),
                state.movement_mass_radii + (movement or 0),
            )
            self.states.append(state)
            previous = obj.time_ms

    def _decay(self, state: LoadState, elapsed_file_ms: float) -> LoadState:
        factor = 2 ** (-elapsed_file_ms / self.half_life_file_ms)
        return LoadState(state.onset_mass * factor, state.movement_mass_radii * factor)

    def before(self, time_ms: float) -> LoadState:
        i = bisect_left(self.times, time_ms) - 1
        if i < 0:
            return LoadState(0.0, 0.0)
        return self._decay(self.states[i], time_ms - self.times[i])


@dataclass(frozen=True, slots=True)
class GameplaySegment:
    time_range: TimeRange
    duration_gameplay_ms: float
    partial_window: bool
    first_object_index: int | None
    last_object_index: int | None
    summary: GameplaySummary
    complete_sliders: int
    target_onsets_per_second: float
    intervals_relative_to_median: Distribution
    head_distance_sum_radii: float
    tail_distance_sum_radii: float
    complete_slider_distance_sum_radii: float
    slider_occupied_ms: float
    spinner_occupied_ms: float
    occupied_ms: float
    object_free_gaps_ms: Distribution
    visual_summary: VisualSummary | None
    load_before_start: LoadState
    load_before_end: LoadState
    peak_onset_mass: float
    peak_movement_mass_radii: float


@dataclass(frozen=True, slots=True)
class SegmentReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    gameplay_version: str
    reference_schema: str
    geometry_upstream_revision: str
    geometry_package_version: str
    mods: int
    clock_rate: float
    query: SegmentQuery
    analyzed_range: TimeRange | None
    total_map_objects: int
    visual_algorithm_version: str | None
    visual_reference_schema: str | None
    visual_pair_checks: int | None
    visual_trace_segment_checks: int | None
    segments: tuple[GameplaySegment, ...]


class _TimeUnion:
    """Sorted disjoint occupied intervals, including point events for circles."""

    def __init__(self, objects: Iterable[GameplayObject]) -> None:
        starts: list[float] = []
        ends: list[float] = []
        for obj in objects:
            if ends and obj.time_ms <= ends[-1]:
                ends[-1] = max(ends[-1], obj.end_time_ms)
            else:
                starts.append(obj.time_ms)
                ends.append(obj.end_time_ms)
        self.starts = starts
        self.ends = ends

    def clipped(self, bounds: TimeRange) -> Iterator[tuple[float, float]]:
        first = bisect_left(self.ends, bounds.start_ms)
        last = bisect_left(self.starts, bounds.end_ms)
        for i in range(first, last):
            yield max(self.starts[i], bounds.start_ms), min(self.ends[i], bounds.end_ms)

    def occupied_ms(self, bounds: TimeRange) -> float:
        return sum(end - start for start, end in self.clipped(bounds))

    def gaps(self, bounds: TimeRange) -> list[float]:
        gaps: list[float] = []
        cursor = bounds.start_ms
        for start, end in self.clipped(bounds):
            if start > cursor:
                gaps.append(start - cursor)
            cursor = end
        if cursor < bounds.end_ms:
            gaps.append(bounds.end_ms - cursor)
        return gaps


def _window_ranges(bounds: TimeRange, query: SegmentQuery) -> Iterator[TimeRange]:
    if query.window_ms is None:
        yield bounds
        return
    step = query.step_ms if query.step_ms is not None else query.window_ms
    count = ceil(bounds.duration_ms / step)
    if count > MAX_WINDOWS:
        raise ValueError(f"Too many windows (maximum {MAX_WINDOWS}); increase step or narrow range")
    for i in range(count):
        start = bounds.start_ms + step * i
        if start >= bounds.end_ms:
            break
        yield TimeRange(start, min(start + query.window_ms, bounds.end_ms))


def _local_transitions(
    report: GameplayReport,
    objects: tuple[GameplayObject, ...],
    first: int,
    last: int,
    bounds: TimeRange,
) -> tuple[Transition, ...]:
    result: list[Transition] = []
    for row in report.transitions[first : max(first, last - 1)]:
        if not result:
            # The previous interval/third head may be outside the window.
            row = replace(
                row,
                interval_ratio_to_previous=None,
                circle_spacing_ratio_to_previous=None,
                signed_circle_turn_deg=None,
            )
        if objects[row.target_index - 1].end_time_ms > bounds.end_ms:
            # An onset can be inside an overlapping slider whose tail lies outside.
            row = replace(
                row,
                tail_spacing_radii=None,
                tail_velocity_radii_per_second=None,
                engine=replace(
                    row.engine,
                    minimum_jump_distance_r50=None,
                    minimum_jump_time_ms=None,
                ),
            )
        result.append(row)
    return tuple(result)


def measure_segments(
    beatmap: ParsedBeatmap,
    effective: tuple[GameplayObject, ...],
    preprocessing: tuple[EngineMovement, ...],
    query: SegmentQuery,
    *,
    upstream_revision: str,
    package_version: str,
    visual_objects: tuple[VisualObject, ...] | None = None,
    playback: PlaybackContext = NOMOD,
) -> SegmentReport:
    report = measure_gameplay(
        beatmap,
        effective,
        preprocessing,
        upstream_revision=upstream_revision,
        package_version=package_version,
        playback=playback,
    )
    bounds = query.time_range
    if bounds is None and effective:
        # Half-open millisecond extent includes the final head even on a window boundary.
        bounds = TimeRange(effective[0].time_ms, floor(max(o.end_time_ms for o in effective)) + 1)

    visual = None
    if visual_objects is not None:
        if len(visual_objects) != len(effective) or any(
            (a.kind, a.time_ms, a.x, a.y, a.radius) != (b.kind, b.time_ms, b.x, b.y, b.radius)
            for a, b in zip(effective, visual_objects, strict=True)
        ):
            raise ValueError("Visual and gameplay object geometry mismatch")
        visual = measure_visual_context(
            beatmap,
            visual_objects,
            bounds,
            upstream_revision=upstream_revision,
            package_version=package_version,
            playback=playback,
        )
    visual_times = [h.time_ms for h in visual.heads] if visual is not None else []
    segments: list[GameplaySegment] = []
    if bounds is not None:
        head_times = [obj.time_ms for obj in effective]
        slider_starts = [slider.start_ms for slider in report.sliders]
        occupied = _TimeUnion(effective)
        slider_occupied = _TimeUnion(o for o in effective if o.kind == "slider")
        spinner_occupied = _TimeUnion(o for o in effective if o.kind == "spinner")
        rate = playback.clock_rate
        load = _LoadHistory(effective, report, query.load_half_life_ms * rate)
        for window in _window_ranges(bounds, query):
            first = bisect_left(head_times, window.start_ms)
            last = bisect_left(head_times, window.end_ms)
            transitions = _local_transitions(report, effective, first, last, window)
            sliders = tuple(
                s
                for s in report.sliders[
                    bisect_left(slider_starts, window.start_ms) : bisect_left(
                        slider_starts, window.end_ms
                    )
                ]
                if s.end_ms <= window.end_ms
            )
            summary = summarize_gameplay(effective[first:last], transitions, sliders)
            median_interval = summary.positive_onset_intervals_ms.median
            relative_intervals = distribution(
                [
                    t.onset_interval_ms / median_interval
                    for t in transitions
                    if t.onset_interval_ms > 0 and t.head_spacing_radii is not None
                ]
                if median_interval is not None
                else []
            )
            load_start = load.before(window.start_ms)
            load_end = load.before(window.end_ms)
            local_states = load.states[first:last]
            segments.append(
                GameplaySegment(
                    time_range=window,
                    duration_gameplay_ms=window.duration_ms / rate,
                    partial_window=(
                        query.window_ms is not None
                        and window.end_ms < window.start_ms + query.window_ms
                    ),
                    first_object_index=first if first < last else None,
                    last_object_index=last - 1 if first < last else None,
                    summary=summary,
                    complete_sliders=len(sliders),
                    target_onsets_per_second=(
                        1000
                        * rate
                        * (summary.total_circles + summary.total_sliders)
                        / window.duration_ms
                    ),
                    intervals_relative_to_median=relative_intervals,
                    head_distance_sum_radii=sum(t.head_spacing_radii or 0 for t in transitions),
                    tail_distance_sum_radii=sum(t.tail_spacing_radii or 0 for t in transitions),
                    complete_slider_distance_sum_radii=sum(
                        s.traversal_length_radii for s in sliders
                    ),
                    slider_occupied_ms=slider_occupied.occupied_ms(window) / rate,
                    spinner_occupied_ms=spinner_occupied.occupied_ms(window) / rate,
                    occupied_ms=occupied.occupied_ms(window) / rate,
                    object_free_gaps_ms=distribution([g / rate for g in occupied.gaps(window)]),
                    visual_summary=(
                        summarize_visual(
                            visual.heads[
                                bisect_left(visual_times, window.start_ms) : bisect_left(
                                    visual_times, window.end_ms
                                )
                            ]
                        )
                        if visual is not None
                        else None
                    ),
                    load_before_start=load_start,
                    load_before_end=load_end,
                    peak_onset_mass=max(
                        [load_start.onset_mass, *(s.onset_mass for s in local_states)]
                    ),
                    peak_movement_mass_radii=max(
                        [
                            load_start.movement_mass_radii,
                            *(s.movement_mass_radii for s in local_states),
                        ]
                    ),
                )
            )
    return SegmentReport(
        source_sha256=report.source_sha256,
        parser_version=report.parser_version,
        algorithm_version=VERSION,
        gameplay_version=report.algorithm_version,
        reference_schema=report.reference_schema,
        geometry_upstream_revision=report.geometry_upstream_revision,
        geometry_package_version=report.geometry_package_version,
        mods=report.mods,
        clock_rate=report.clock_rate,
        query=query,
        analyzed_range=bounds,
        total_map_objects=len(effective),
        visual_algorithm_version=visual.algorithm_version if visual is not None else None,
        visual_reference_schema=visual.reference_schema if visual is not None else None,
        visual_pair_checks=visual.pair_checks if visual is not None else None,
        visual_trace_segment_checks=visual.trace_segment_checks if visual is not None else None,
        segments=tuple(segments),
    )
