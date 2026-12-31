"""NM skill-search candidates. Keep the v2 detector available for historical profiles."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from statistics import median

from osu_skill_lab.analysis.gameplay import GameplayReport, Transition
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.pattern_candidates import (
    RULE,
    PatternReport,
    PatternSpan,
    _head_distances,
    _ranges,
    _rate,
    _span,
    _turns,
    measure_pattern_candidates,
)
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE

VERSION = "gameplay-pattern-candidates/3"
CATALOGUE_VERSION = "gameplay-pattern-candidates/9"


@dataclass(frozen=True, slots=True)
class SkillRule:
    axis_tolerance_deg: float = 30
    linear_min_spacing: float = 4
    linear_min_velocity: float = 20  # circle radii per gameplay second
    cut_min_jump_ratio: float = 1.8
    cut_min_rise_radii: float = 1.25
    cut_min_side_steps: int = 2


SKILL_RULE = SkillRule()


@dataclass(frozen=True, slots=True)
class JumpRule:
    min_spacing_radii: float = 3.5
    min_velocity_radii_per_second: float = 12
    min_rate: float = 3
    min_wide_fraction: float = 0.75
    min_median_turn_deg: float = 60


JUMP_RULE = JumpRule()


def catalogue_patterns(
    beatmap: ParsedBeatmap, report: GameplayReport, *, nine_note_streams: bool = False
) -> PatternReport:
    """Five-note patterns, including slower wide snap aim sequences."""
    baseline = measure_skill_patterns(
        beatmap, report, spaced_subsections=True, nine_note_streams=nine_note_streams
    )
    spans = [s for s in baseline.spans if s.candidate not in {"jump", "linear_jump"}]
    cuts = {s.cut_target_ms for s in spans if s.candidate == "cutstream"}
    for run in tapping_runs(report):
        if run[-1].to_kind == "slider":
            run = run[:-1]
        if len(run) < 4:
            continue
        distances = _head_distances(run)
        if _rate(run) >= RULE.base.stream_min_rate:
            for i in range(2, len(run) - 2):
                peak = distances[i]
                side = max(distances[i - 2 : i] + distances[i + 1 : i + 3])
                turns = _turns(run[i - 2 : i]) + _turns(run[i + 1 : i + 3])
                if (
                    0 < side < RULE.base.long_step_radii
                    and peak >= side * RULE.cut_spacing_ratio
                    and peak - side >= SKILL_RULE.cut_min_rise_radii
                    and len(turns) == 2
                    and max(abs(a) for a in turns) <= RULE.arc_max_turn_deg
                    and run[i].end_ms not in cuts
                ):
                    spans.append(
                        _span(
                            report,
                            run[i - 2 : i + 3],
                            "cutstream",
                            cut_target_ms=run[i].end_ms,
                            cut_ratio=peak / side,
                        )
                    )
                    cuts.add(run[i].end_ms)
        # A peak at the edge of a regular circle run can have only one
        # supporting step on that side. Never discard available context
        # inside the run to make a five-head window qualify.
        for window, peak_index in ((run[:4], 1), (run[-4:], 2)):
            steps = _head_distances(window)
            sides = steps[:peak_index] + steps[peak_index + 1 :]
            peak, side = steps[peak_index], max(sides)
            turns = _turns(window[2:] if peak_index == 1 else window[:2])
            target = window[peak_index].end_ms
            if (
                _rate(window) >= RULE.base.stream_min_rate
                and min(sides) > 0
                and side < RULE.base.long_step_radii
                and peak >= side * RULE.cut_spacing_ratio
                and peak - side >= SKILL_RULE.cut_min_rise_radii
                and len(turns) == 1
                and abs(turns[0]) <= RULE.arc_max_turn_deg
                and target not in cuts
            ):
                spans.append(
                    _span(report, window, "cutstream", cut_target_ms=target, cut_ratio=peak / side)
                )
                cuts.add(target)
        wide = [
            d >= JUMP_RULE.min_spacing_radii
            and 1000 * d / t.onset_interval_ms >= JUMP_RULE.min_velocity_radii_per_second
            for d, t in zip(distances, run, strict=True)
        ]
        jump_windows = []
        for i in range(len(run) - 3):
            window = run[i : i + 4]
            turns = _turns(window)
            jump_windows.append(
                _rate(window) >= JUMP_RULE.min_rate
                and sum(wide[i : i + 4]) >= 4 * JUMP_RULE.min_wide_fraction
                and bool(turns)
                and median(abs(a) for a in turns) >= JUMP_RULE.min_median_turn_deg
            )
        for first, last in _ranges(jump_windows, 4):
            spans.append(_span(report, run[first:last], "jump"))
        spans.extend(_linear_spans(report, run, wide))
    return replace(
        baseline,
        algorithm_version=CATALOGUE_VERSION + ("-nine" if nine_note_streams else ""),
        spans=tuple(
            sorted(
                (s for s in spans if s.note_count >= 5),
                key=lambda s: (s.start_ms, s.end_ms, s.candidate),
            )
        ),
    )


NINE_WITH_BURSTS = "nine-with-bursts/1"


def retain_nine_note_bursts(
    baseline: tuple[PatternSpan, ...], nine: tuple[PatternSpan, ...]
) -> tuple[PatternSpan, ...]:
    """Keep regular nine-head bursts unless the same run qualified as a stream.

    The tapping detector accepts a terminal slider head. The flow detector
    requires circles and can also reject a run on turn geometry. Lowering the
    length boundary alone drops both classes of bursts from the experiment.
    """
    promoted = {
        (s.start_index, s.end_index) for s in nine if s.candidate == "stream" and s.note_count == 9
    }
    restored = (
        s
        for s in baseline
        if s.candidate in ("burst", "spaced_burst")
        and s.note_count == 9
        and (s.start_index, s.end_index) not in promoted
    )
    return tuple(sorted((*nine, *restored), key=lambda s: (s.start_ms, s.end_ms, s.candidate)))


def _axis_offset(direction: float, reference: float) -> float:
    """Signed orientation difference, identifying opposite directions."""
    return (direction - reference + 90) % 180 - 90


def _linear_spans(
    report: GameplayReport, run: Sequence[Transition], wide: Sequence[bool]
) -> Iterator[PatternSpan]:
    # Directions are needed only relative to the first step of a window.
    # Missing turns reset the reference and cannot qualify inside a window.
    directions = [0.0]
    for transition in run[1:]:
        turn = transition.signed_circle_turn_deg
        directions.append(0.0 if turn is None else (directions[-1] + turn) % 180)

    tolerance = 2 * SKILL_RULE.axis_tolerance_deg
    first: int | None = None
    last = 0
    low = high = 0.0
    for i in range(len(run) - 3):
        offsets = [_axis_offset(angle, directions[i]) for angle in directions[i : i + 4]]
        minimum, maximum = min(offsets), max(offsets)
        matches = (
            sum(wide[i : i + 4]) >= 4 * JUMP_RULE.min_wide_fraction
            and _rate(run[i : i + 4]) >= JUMP_RULE.min_rate
            and len(_turns(run[i : i + 4])) == 3
            and maximum - minimum <= tolerance
        )
        if first is not None:
            offset = _axis_offset(directions[i + 3], directions[first])
            extended_low, extended_high = min(low, offset), max(high, offset)
            if matches and extended_high - extended_low <= tolerance:
                low, high, last = extended_low, extended_high, i + 4
                continue
            yield replace(
                _span(report, run[first:last], "linear_jump"),
                axis_deviation_deg=(high - low) / 2,
            )
            first = None
        if matches:
            first, last, low, high = i, i + 4, minimum, maximum
    if first is not None:
        yield replace(
            _span(report, run[first:last], "linear_jump"),
            axis_deviation_deg=(high - low) / 2,
        )


def tapping_runs(report: GameplayReport) -> Iterator[list[Transition]]:
    """Contiguous regular taps; a slider head can end a run."""
    run: list[Transition] = []
    for t in report.transitions:
        valid = t.from_kind == "circle" and t.to_kind != "spinner" and t.onset_interval_ms > 0
        if run and (
            not valid or abs(t.onset_interval_ms / run[0].onset_interval_ms - 1) > ANCHOR_TOLERANCE
        ):
            yield run
            run = []
        if valid:
            run.append(t)
    if run:
        yield run


def _linear_pair(a: Transition, b: Transition) -> bool:
    angle = b.signed_circle_turn_deg
    if angle is None or a.head_spacing_radii is None or b.head_spacing_radii is None:
        return False
    return (
        min(abs(angle), 180 - abs(angle)) <= SKILL_RULE.axis_tolerance_deg
        and min(a.head_spacing_radii, b.head_spacing_radii) >= SKILL_RULE.linear_min_spacing
        and min(
            a.head_spacing_radii / a.onset_interval_ms, b.head_spacing_radii / b.onset_interval_ms
        )
        * 1000
        >= SKILL_RULE.linear_min_velocity
    )


def _spacing_changes(report: GameplayReport, run: Sequence[Transition]) -> Iterator[PatternSpan]:
    steps = SKILL_RULE.cut_min_side_steps
    if (
        len(run) < 2 * steps
        or 1000 / median(t.onset_interval_ms for t in run) < RULE.base.stream_min_rate
    ):
        return
    distances = [t.head_spacing_radii or 0 for t in run]
    for i in range(steps, len(run) - steps + 1):
        tight = max(distances[i - steps : i])
        wide = min(distances[i : i + steps])
        if tight > 0 and wide >= max(
            RULE.base.separated_radii,
            tight * SKILL_RULE.cut_min_jump_ratio,
            tight + SKILL_RULE.cut_min_rise_radii,
        ):
            yield _span(
                report,
                run[i - steps : i + steps],
                "cutstream",
                cut_target_ms=run[i].end_ms,
                cut_ratio=wide / tight,
            )


def measure_skill_patterns(
    beatmap: ParsedBeatmap,
    report: GameplayReport,
    *,
    spaced_subsections: bool = False,
    nine_note_streams: bool = False,
) -> PatternReport:
    min_stream_notes = 9 if nine_note_streams else RULE.base.min_stream_notes
    baseline = measure_pattern_candidates(
        beatmap, report, spaced_subsections=spaced_subsections, min_stream_notes=min_stream_notes
    )
    spans = [
        s for s in baseline.spans if s.candidate not in {"burst", "spaced_burst", "linear_jump"}
    ]
    cuts = {s.cut_target_ms for s in spans if s.candidate == "cutstream"}
    covered = 0
    for run in tapping_runs(report):
        covered += sum(t.to_kind == "circle" for t in run)
        matches = [_linear_pair(a, b) for a, b in zip(run, run[1:], strict=False)]
        for first, last in _ranges(matches, 2):
            spans.append(_span(report, run[first:last], "linear_jump"))
        circles = run[:-1] if run[-1].to_kind == "slider" else run
        spans.extend(s for s in _spacing_changes(report, circles) if s.cut_target_ms not in cuts)
        if (
            not (4 <= len(run) < min_stream_notes - 1)
            or 1000 / median(t.onset_interval_ms for t in run) < RULE.base.stream_min_rate
        ):
            continue
        distances = [t.head_spacing_radii or 0 for t in run]
        if (
            sum(d >= RULE.base.long_step_radii for d in distances)
            > len(run) * RULE.base.stream_max_long_fraction
        ):
            continue
        spans.append(_span(report, run, "burst"))
        if (
            sum(d >= RULE.base.separated_radii for d in distances)
            >= len(run) * RULE.base.spaced_min_separated_fraction
        ):
            spans.append(_span(report, run, "spaced_burst"))
    slider_pairs = [s for s in spans if s.candidate == "slider_jump"]
    start = 0
    for i, pair in enumerate(slider_pairs):
        if i + 1 < len(slider_pairs) and pair.end_index == slider_pairs[i + 1].start_index:
            continue
        if start < i:
            rows = report.transitions[slider_pairs[start].start_index : pair.end_index]
            spans.append(_span(report, rows, "slider_jump"))
        start = i + 1
    return replace(
        baseline,
        algorithm_version=VERSION + ("-nine" if nine_note_streams else ""),
        examined_circle_transitions=covered,
        spans=tuple(sorted(spans, key=lambda s: (s.start_ms, s.end_ms, s.candidate))),
    )
