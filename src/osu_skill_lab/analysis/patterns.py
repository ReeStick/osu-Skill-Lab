"""Experimental NoMod circle-series measurements in raw file coordinates."""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from math import hypot, isfinite
from statistics import fmean, median

from osu_skill_lab.analysis.models import HitCircle, ParsedBeatmap, TimingPoint

ALGORITHM_VERSION = "quarter-beat-circle-series/1"
INTERVAL_TOLERANCE = 0.10
MIN_SERIES_NOTES = 3
INTERVAL_VERSION = "regular-circle-intervals/1"
ANCHOR_TOLERANCE = 0.05


@dataclass(frozen=True, slots=True)
class IntervalRun:
    start_ms: float
    end_ms: float
    note_count: int
    first_interval_ms: float
    mean_interval_ms: float
    median_raw_spacing_px: float
    max_raw_spacing_px: float


@dataclass(frozen=True, slots=True)
class IntervalReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    mods: tuple[str, ...]
    interval_relative_tolerance: float
    minimum_series_notes: int
    runs: tuple[IntervalRun, ...]


def _spacing(circles: list[HitCircle]) -> tuple[float, float]:
    distances = [
        hypot(right.position.x - left.position.x, right.position.y - left.position.y)
        for left, right in pairwise(circles)
    ]
    return median(distances), max(distances)


def regular_circle_runs(beatmap: ParsedBeatmap) -> Iterator[tuple[HitCircle, ...]]:
    """Partition positive circle-to-circle intervals independently of timing points."""
    run: list[HitCircle] = []
    for hit in beatmap.hit_objects:
        if not isinstance(hit, HitCircle):
            if len(run) >= MIN_SERIES_NOTES:
                yield tuple(run)
            run.clear()
            continue
        if run:
            previous = run[-1]
            delta = hit.start_time_ms - previous.start_time_ms
            if delta <= 0:
                if len(run) >= MIN_SERIES_NOTES:
                    yield tuple(run)
                run.clear()
            elif len(run) >= 2:
                anchor = run[1].start_time_ms - run[0].start_time_ms
                if abs(delta - anchor) > anchor * ANCHOR_TOLERANCE:
                    if len(run) >= MIN_SERIES_NOTES:
                        yield tuple(run)
                    run.clear()
                    # The changed interval starts a new run at the shared boundary.
                    run.append(previous)
        run.append(hit)
    if len(run) >= MIN_SERIES_NOTES:
        yield tuple(run)


def inspect_intervals(beatmap: ParsedBeatmap) -> IntervalReport:
    runs: list[IntervalRun] = []
    for circles in regular_circle_runs(beatmap):
        start = circles[0].start_time_ms
        end = circles[-1].start_time_ms
        spacing, peak = _spacing(list(circles))
        runs.append(
            IntervalRun(
                start,
                end,
                len(circles),
                circles[1].start_time_ms - start,
                (end - start) / (len(circles) - 1),
                spacing,
                peak,
            )
        )
    return IntervalReport(
        beatmap.source_sha256,
        beatmap.parser_version,
        INTERVAL_VERSION,
        (),
        ANCHOR_TOLERANCE,
        MIN_SERIES_NOTES,
        tuple(runs),
    )


@dataclass(frozen=True, slots=True)
class CircleSeries:
    start_ms: float
    end_ms: float
    note_count: int
    red_bpm: float
    mean_interval_ms: float
    median_raw_spacing_px: float
    max_raw_spacing_px: float


@dataclass(frozen=True, slots=True)
class SeriesQuery:
    min_notes: int = MIN_SERIES_NOTES
    min_bpm: float = 0
    max_bpm: float | None = None
    min_spacing_px: float = 0
    max_spacing_px: float | None = None

    def __post_init__(self) -> None:
        if self.min_notes < MIN_SERIES_NOTES:
            raise ValueError(f"Minimum notes must be at least {MIN_SERIES_NOTES}")
        for lower, upper in (
            (self.min_bpm, self.max_bpm),
            (self.min_spacing_px, self.max_spacing_px),
        ):
            if not isfinite(lower) or lower < 0:
                raise ValueError("Lower bounds must be finite and nonnegative")
            if upper is not None and (not isfinite(upper) or upper < lower):
                raise ValueError("Upper bounds must be finite and at least the lower bound")

    def matches(self, series: CircleSeries) -> bool:
        bpm = series.red_bpm
        spacing = series.median_raw_spacing_px
        return (
            series.note_count >= self.min_notes
            and bpm >= self.min_bpm
            and (self.max_bpm is None or bpm <= self.max_bpm)
            and spacing >= self.min_spacing_px
            and (self.max_spacing_px is None or spacing <= self.max_spacing_px)
        )


@dataclass(frozen=True, slots=True)
class PatternReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    mods: tuple[str, ...]
    interval_relative_tolerance: float
    minimum_series_notes: int
    query: SeriesQuery
    series_count: int
    longest_series_notes: int | None
    circle_count: int
    circles_before_first_red_point: int
    matches: tuple[CircleSeries, ...]


def _measure_series(circles: list[HitCircle], timing: TimingPoint) -> CircleSeries:
    intervals: list[float] = []
    spacing, peak = _spacing(circles)
    for left, right in pairwise(circles):
        intervals.append(right.start_time_ms - left.start_time_ms)
    return CircleSeries(
        start_ms=circles[0].start_time_ms,
        end_ms=circles[-1].start_time_ms,
        note_count=len(circles),
        red_bpm=60_000 / timing.beat_length,
        mean_interval_ms=fmean(intervals),
        median_raw_spacing_px=spacing,
        max_raw_spacing_px=peak,
    )


def inspect_patterns(beatmap: ParsedBeatmap, query: SeriesQuery | None = None) -> PatternReport:
    """Find maximal consecutive circle runs spaced at 1/4 of the active red beat.

    A non-circle, nonmatching interval or red timing boundary ends a run.
    All query predicates apply to the same run. No gameplay or skill rating
    is inferred from this deliberately narrow detector.
    """
    query = query if query is not None else SeriesQuery()
    red_points = [point for point in beatmap.timing_points if point.uninherited]
    red_index = -1
    run: list[HitCircle] = []
    series: list[CircleSeries] = []
    circle_count = 0
    before_first_red = 0

    def finish_run() -> None:
        if len(run) >= MIN_SERIES_NOTES:
            series.append(_measure_series(run, red_points[red_index]))
        run.clear()

    for hit in beatmap.hit_objects:
        while (
            red_index + 1 < len(red_points)
            and red_points[red_index + 1].time_ms <= hit.start_time_ms
        ):
            finish_run()
            red_index += 1
        if not isinstance(hit, HitCircle):
            finish_run()
            continue
        circle_count += 1
        if red_index < 0:
            before_first_red += 1
            continue
        if run:
            expected = red_points[red_index].beat_length / 4
            delta = hit.start_time_ms - run[-1].start_time_ms
            if delta <= 0 or abs(delta - expected) > expected * INTERVAL_TOLERANCE:
                finish_run()
        run.append(hit)
    finish_run()
    return PatternReport(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        algorithm_version=ALGORITHM_VERSION,
        mods=(),
        interval_relative_tolerance=INTERVAL_TOLERANCE,
        minimum_series_notes=MIN_SERIES_NOTES,
        query=query,
        series_count=len(series),
        longest_series_notes=max((span.note_count for span in series), default=None),
        circle_count=circle_count,
        circles_before_first_red_point=before_first_red,
        matches=tuple(span for span in series if query.matches(span)),
    )
