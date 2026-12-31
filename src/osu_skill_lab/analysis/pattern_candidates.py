"""Exploratory pattern rules on versioned movement and rhythm measurements."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import chain
from statistics import median
from typing import Literal

from osu_skill_lab.analysis.circle_windows import RULE as BASE_RULE
from osu_skill_lab.analysis.circle_windows import WindowRule
from osu_skill_lab.analysis.gameplay import GameplayReport, Transition
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE, regular_circle_runs

VERSION = "gameplay-pattern-candidates/2"
Kind = Literal[
    "jump",
    "linear_jump",
    "stream",
    "spaced_stream",
    "burst",
    "spaced_burst",
    "cutstream",
    "slider_jump",
]


@dataclass(frozen=True, slots=True)
class PatternRule:
    base: WindowRule = BASE_RULE
    arc_min_turn_deg: float = 15
    arc_max_turn_deg: float = 90
    arc_max_spacing_ratio: float = 2
    linear_max_turn_deg: float = 30
    cut_spacing_ratio: float = 2
    cut_context_steps: int = 2
    cadence_context_steps: int = 4


RULE = PatternRule()


@dataclass(frozen=True, slots=True)
class PatternSpan:
    candidate: Kind
    start_index: int
    end_index: int
    start_ms: float
    end_ms: float
    note_count: int
    transitions_per_second: float
    median_interval_ms: float
    nearby_interval_median_ms: float | None
    interval_ratio_to_nearby: float | None
    nearby_interval_count: int
    median_head_spacing_radii: float
    median_tail_spacing_radii: float
    median_tail_gap_ms: float
    median_absolute_turn_deg: float | None
    cut_target_ms: float | None = None
    cut_spacing_ratio: float | None = None
    difficulty_share: float | None = None
    axis_deviation_deg: float | None = None


@dataclass(frozen=True, slots=True)
class PatternReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    gameplay_version: str
    geometry_upstream_revision: str
    geometry_package_version: str
    mods: int
    clock_rate: float
    rule: PatternRule
    interval_relative_tolerance: float
    eligible_circle_transitions: int
    examined_circle_transitions: int
    eligible_slider_transitions: int
    examined_slider_transitions: int
    spans: tuple[PatternSpan, ...]


def _head_distances(rows: Sequence[Transition]) -> list[float]:
    # Callers only use positive circle transitions.
    return [t.head_spacing_radii for t in rows if t.head_spacing_radii is not None]


def _turns(rows: Sequence[Transition]) -> list[float]:
    # The first transition's angle would include an object outside the span.
    return [t.signed_circle_turn_deg for t in rows[1:] if t.signed_circle_turn_deg is not None]


def _rate(rows: Sequence[Transition]) -> float:
    return 1000 * len(rows) / sum(t.onset_interval_ms for t in rows)


def _circle_labels(rows: Sequence[Transition]) -> tuple[str, ...]:
    base = RULE.base
    distances = _head_distances(rows)
    signed = _turns(rows)
    if len(signed) != len(rows) - 1:
        return ()
    turns = [abs(a) for a in signed]
    rate = _rate(rows)
    long_fraction = sum(d >= base.long_step_radii for d in distances) / len(distances)
    if (
        rate >= base.jump_min_rate
        and long_fraction >= base.jump_min_long_fraction
        and median(turns) >= base.jump_min_median_turn_deg
    ):
        return ("jump",)
    if rate < base.stream_min_rate or long_fraction > base.stream_max_long_fraction:
        return ()
    baseline_flow = (
        median(turns) <= base.stream_max_median_turn_deg
        and sum(a >= base.sharp_turn_deg for a in turns) / len(turns)
        <= base.stream_max_sharp_fraction
    )
    significant = [a for a in signed if abs(a) >= RULE.arc_min_turn_deg]
    coherent_arc = (
        len(significant) >= 2
        and (all(a > 0 for a in significant) or all(a < 0 for a in significant))
        and max(turns) <= RULE.arc_max_turn_deg
        and min(distances) > 0
        and max(distances) <= RULE.arc_max_spacing_ratio * min(distances)
    )
    if not (baseline_flow or coherent_arc):
        return ()
    if (
        sum(d >= base.separated_radii for d in distances) / len(distances)
        >= base.spaced_min_separated_fraction
    ):
        return ("stream", "spaced_stream")
    return ("stream",)


def _ranges(labels: Sequence[bool], steps: int) -> Iterator[tuple[int, int]]:
    start: int | None = None
    for stop, matches in enumerate(chain(labels, [False])):
        if matches and start is None:
            start = stop
        elif not matches and start is not None:
            yield start, stop + steps - 1
            start = None


def _nearby_intervals(report: GameplayReport, first: int, last: int) -> list[float]:
    result: list[float] = []
    steps = RULE.cadence_context_steps
    for side in (
        reversed(report.transitions[max(0, first - steps) : first]),
        iter(report.transitions[last : last + steps]),
    ):
        for t in side:
            if t.onset_interval_ms <= 0 or t.head_spacing_radii is None:
                break
            result.append(t.onset_interval_ms)
    return result


def _span(
    report: GameplayReport,
    rows: Sequence[Transition],
    kind: Kind,
    *,
    cut_target_ms: float | None = None,
    cut_ratio: float | None = None,
) -> PatternSpan:
    first = rows[0].target_index - 1
    last = rows[-1].target_index
    intervals = _nearby_intervals(report, first, last)
    nearby = median(intervals) if intervals else None
    interval = median([t.onset_interval_ms for t in rows])
    turns = _turns(rows)
    return PatternSpan(
        candidate=kind,
        start_index=first,
        end_index=last,
        start_ms=rows[0].start_ms,
        end_ms=rows[-1].end_ms,
        note_count=len(rows) + 1,
        transitions_per_second=_rate(rows),
        median_interval_ms=interval,
        nearby_interval_median_ms=nearby,
        interval_ratio_to_nearby=interval / nearby if nearby is not None else None,
        nearby_interval_count=len(intervals),
        median_head_spacing_radii=median(_head_distances(rows)),
        median_tail_spacing_radii=median(
            [t.tail_spacing_radii for t in rows if t.tail_spacing_radii is not None]
        ),
        median_tail_gap_ms=median([t.tail_gap_ms for t in rows]),
        median_absolute_turn_deg=median([abs(a) for a in turns]) if turns else None,
        cut_target_ms=cut_target_ms,
        cut_spacing_ratio=cut_ratio,
    )


def _linear(rows: Sequence[Transition]) -> bool:
    turns = _turns(rows)
    return (
        len(turns) == 1
        and abs(turns[0]) <= RULE.linear_max_turn_deg
        and min(_head_distances(rows)) >= RULE.base.long_step_radii
        and _rate(rows) >= RULE.base.jump_min_rate
    )


def _cuts(
    report: GameplayReport, rows: Sequence[Transition], min_stream_notes: int
) -> Iterator[PatternSpan]:
    if len(rows) + 1 < min_stream_notes or _rate(rows) < RULE.base.stream_min_rate:
        return
    context = RULE.cut_context_steps
    distances = _head_distances(rows)
    for i in range(context, len(rows) - context):
        nearby = distances[i - context : i] + distances[i + 1 : i + context + 1]
        peak = max(nearby)
        if (
            peak <= 0
            or peak >= RULE.base.long_step_radii
            or distances[i] < RULE.base.separated_radii
            or distances[i] < RULE.cut_spacing_ratio * peak
        ):
            continue
        sides = _turns(rows[i - context : i]) + _turns(rows[i + 1 : i + context + 1])
        if len(sides) != 2 * (context - 1) or max(abs(a) for a in sides) > RULE.arc_max_turn_deg:
            continue
        yield _span(
            report,
            rows[i - context : i + context + 1],
            "cutstream",
            cut_target_ms=rows[i].end_ms,
            cut_ratio=distances[i] / peak,
        )


def measure_pattern_candidates(
    beatmap: ParsedBeatmap,
    report: GameplayReport,
    *,
    spaced_subsections: bool = False,
    min_stream_notes: int = RULE.base.min_stream_notes,
) -> PatternReport:
    if (
        beatmap.source_sha256 != report.source_sha256
        or beatmap.parser_version != report.parser_version
    ):
        raise ValueError("Gameplay report identity mismatch")
    positions = {id(o): i for i, o in enumerate(beatmap.hit_objects)}
    spans: list[PatternSpan] = []
    covered = 0
    steps = RULE.base.window_notes - 1
    for run in regular_circle_runs(beatmap):
        rows = report.transitions[positions[id(run[0])] : positions[id(run[-1])]]
        covered += len(rows)
        labels = [_circle_labels(rows[i : i + steps]) for i in range(len(rows) - steps + 1)]
        # A spaced window can be shorter than its containing stream. Record
        # the window starts belonging to already-qualified long streams.
        stream_windows: set[int] = set()
        for label in ("jump", "stream", "spaced_stream"):
            for first, last in _ranges([label in group for group in labels], steps):
                long_enough = last - first + 1 >= min_stream_notes
                if label == "jump":
                    kind: Kind = "jump"
                elif long_enough or (label == "spaced_stream" and first in stream_windows):
                    kind = "stream" if label == "stream" else "spaced_stream"
                    if spaced_subsections and label == "stream":
                        stream_windows.update(range(first, last - steps + 1))
                else:
                    kind = "burst" if label == "stream" else "spaced_burst"
                spans.append(_span(report, rows[first:last], kind))
        for first, last in _ranges([_linear(rows[i : i + 2]) for i in range(len(rows) - 1)], 2):
            spans.append(_span(report, rows[first:last], "linear_jump"))
        spans.extend(_cuts(report, rows, min_stream_notes))
    slider_transitions = 0
    for t in report.transitions:
        if (
            "slider" not in (t.from_kind, t.to_kind)
            or t.tail_spacing_radii is None
            or t.tail_gap_ms <= 0
        ):
            continue
        slider_transitions += 1
        if (
            t.tail_spacing_radii >= RULE.base.long_step_radii
            and t.tail_gap_ms <= 1000 / RULE.base.jump_min_rate
        ):
            spans.append(_span(report, (t,), "slider_jump"))
    return PatternReport(
        report.source_sha256,
        report.parser_version,
        VERSION
        if min_stream_notes == RULE.base.min_stream_notes
        else f"{VERSION}-stream-{min_stream_notes}",
        report.algorithm_version,
        report.geometry_upstream_revision,
        report.geometry_package_version,
        report.mods,
        report.clock_rate,
        RULE,
        ANCHOR_TOLERANCE,
        report.summary.circle_circle_transitions,
        covered,
        report.summary.circle_slider_transitions
        + report.summary.slider_circle_transitions
        + report.summary.slider_slider_transitions,
        slider_transitions,
        tuple(sorted(spans, key=lambda span: (span.start_ms, span.end_ms, span.candidate))),
    )
