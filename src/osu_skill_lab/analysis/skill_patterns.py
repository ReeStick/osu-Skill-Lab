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
    _ranges,
    _span,
    measure_pattern_candidates,
)
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE

VERSION = "gameplay-pattern-candidates/3"


@dataclass(frozen=True, slots=True)
class SkillRule:
    axis_tolerance_deg: float = 30
    linear_min_spacing: float = 4
    linear_min_velocity: float = 20  # circle radii per gameplay second
    cut_min_jump_ratio: float = 1.8
    cut_min_rise_radii: float = 1.25
    cut_min_side_steps: int = 2


SKILL_RULE = SkillRule()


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


def measure_skill_patterns(beatmap: ParsedBeatmap, report: GameplayReport) -> PatternReport:
    baseline = measure_pattern_candidates(beatmap, report)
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
            not (4 <= len(run) <= 8)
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
        algorithm_version=VERSION,
        examined_circle_transitions=covered,
        spans=tuple(sorted(spans, key=lambda s: (s.start_ms, s.end_ms, s.candidate))),
    )
