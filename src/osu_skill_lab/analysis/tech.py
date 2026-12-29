"""Experimental NoMod Tech candidates from coincident local demands."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from itertools import pairwise
from math import hypot
from statistics import median

from osu_skill_lab.analysis import skill_difficulty
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.gameplay import (
    EngineMovement,
    GameplayObject,
    GameplayReport,
    SliderTraversal,
    Transition,
    measure_gameplay,
)
from osu_skill_lab.analysis.models import ParsedBeatmap

VERSION = "tech-candidates/1"


@dataclass(frozen=True, slots=True)
class TechRule:
    max_interval_ms: int = 450
    short_interval_ms: int = 150
    rhythm_ratio: float = 1.3
    double_min: float = 1.85
    double_max: float = 2.2
    velocity_ratio: float = 1.7
    peak_velocity: float = 12
    median_velocity: float = 8
    spacing_ratio: float = 1.6
    min_spacing: float = 2
    turn_range_deg: float = 65
    slider_length: float = 2.5
    slider_speed: float = 14
    shaped_speed: float = 10
    path_chord_ratio: float = 1.35
    slider_speed_ratio: float = 1.4
    slider_exit_velocity: float = 18
    min_difficulty: float = 0.15
    min_coverage: float = 0.15
    sustained_heads: int = 10


RULE = TechRule()


@dataclass(frozen=True, slots=True)
class TechWindow:
    start_index: int
    start_ms: float
    end_ms: float
    rhythm_control: bool
    slider_control: bool
    slider_tech: bool
    rhythm_changes: int
    velocity_changes: int
    spacing_changes: int
    turn_range_deg: float
    sliders: int
    fast_sliders: int
    shaped_or_repeated_sliders: int
    slider_speed_change: bool
    fast_exits: int


@dataclass(frozen=True, slots=True)
class TechExample:
    start_ms: float
    end_ms: float
    note_count: int
    difficulty_share: float
    window: TechWindow


@dataclass(frozen=True, slots=True)
class TechResult:
    is_candidate: bool
    difficulty_share: float
    coverage: float
    sections: int
    longest_notes: int
    examples: tuple[TechExample, ...]


@dataclass(frozen=True, slots=True)
class TechReport:
    source_sha256: str
    identity_sha256: str
    configuration: dict[str, object]
    tech: TechResult
    slider_tech: TechResult


def jump_motion(t: Transition) -> tuple[float, float]:
    # The full onset interval overstates the time available after a slider.
    if t.from_kind == "slider":
        distance = t.engine.minimum_jump_distance_r50
        elapsed = t.engine.minimum_jump_time_ms
        if distance is None or elapsed is None:
            raise ValueError("Missing slider exit geometry")
        d = distance / 50
    else:
        if t.head_spacing_radii is None:
            raise ValueError("Missing head geometry")
        d = t.head_spacing_radii
        elapsed = t.onset_interval_ms
    return d, 1000 * d / max(25, elapsed)


def _changes(values: list[float], ratio: float, floor: float) -> int:
    return sum(max(a, b) >= max(floor, ratio * min(a, b)) for a, b in pairwise(values))


def shaped_slider(slider: SliderTraversal, obj: GameplayObject) -> bool:
    """Check a single span. An even repeat has zero chord regardless of curvature."""
    speed = slider.traversal_velocity_radii_per_second or 0
    chord = hypot(obj.end_x - obj.x, obj.end_y - obj.y) / obj.radius
    return (
        slider.path_length_radii >= RULE.slider_length
        and speed >= RULE.shaped_speed
        and (slider.span_count >= 2 or slider.path_length_radii >= RULE.path_chord_ratio * chord)
    )


def _window(
    i: int,
    steps: tuple[Transition, ...],
    sliders: dict[int, SliderTraversal],
    objects: tuple[GameplayObject, ...],
) -> TechWindow | None:
    dt = [t.onset_interval_ms for t in steps]
    if (
        min(dt) <= 0
        or max(dt) > RULE.max_interval_ms
        or any("spinner" in (t.from_kind, t.to_kind) for t in steps)
    ):
        return None
    motion = [jump_motion(t) for t in steps]
    velocity = [v for _, v in motion]
    speed_changes = _changes(velocity, RULE.velocity_ratio, RULE.peak_velocity)
    spacing_changes = _changes([d for d, _ in motion], RULE.spacing_ratio, RULE.min_spacing)
    ratios = [max(a, b) / min(a, b) for a, b in pairwise(dt)]
    changes = sum(q >= RULE.rhythm_ratio for q in ratios)
    irregular = any(
        RULE.rhythm_ratio <= q < RULE.double_min or q >= RULE.double_max for q in ratios
    )
    # First angle depends on a head outside this window.
    turns = [
        abs(t.signed_circle_turn_deg) for t in steps[1:] if t.signed_circle_turn_deg is not None
    ]
    turn_range = max(turns) - min(turns) if turns else 0.0
    pivot = turn_range >= RULE.turn_range_deg

    fast = shaped = exits = 0
    speeds = []
    # Only the first four heads have an exit inside this five-head window.
    for offset in range(4):
        slider = sliders.get(i + offset)
        if slider is None:
            continue
        v = slider.traversal_velocity_radii_per_second
        if v is None or v <= 0:
            continue
        speeds.append(v)
        exits += velocity[offset] >= RULE.slider_exit_velocity
        if slider.path_length_radii < RULE.slider_length:
            continue
        fast += v >= RULE.slider_speed
        shaped += shaped_slider(slider, objects[slider.object_index])
    varied = _changes(speeds, RULE.slider_speed_ratio, RULE.peak_velocity) > 0
    joint = (
        changes >= 2
        and min(dt) <= RULE.short_interval_ms
        and speed_changes >= 2
        and spacing_changes >= 1
        and median(velocity) >= RULE.median_velocity
    )
    rhythm_control = joint and irregular and (spacing_changes >= 2 or pivot)
    slider_control = (
        joint and (pivot or irregular) and (shaped > 0 or varied or (fast > 0 and exits > 0))
    )
    slider_tech = (
        len(speeds) >= 2
        and (fast > 0 or shaped > 0)
        and (varied or shaped > 0)
        # Alternating slider velocity alone can occur on a stationary, regular pattern.
        and (changes >= 2 or speed_changes >= 2 or (varied and shaped > 0 and exits >= 2))
    )
    if not (rhythm_control or slider_control or slider_tech):
        return None
    return TechWindow(
        i,
        steps[0].start_ms,
        steps[-1].end_ms,
        rhythm_control,
        slider_control,
        slider_tech,
        changes,
        speed_changes,
        spacing_changes,
        turn_range,
        len(speeds),
        fast,
        shaped,
        varied,
        exits,
    )


def _summary(
    windows: list[TechWindow],
    heads: int,
    share: Callable[[int, int], tuple[float, float]],
) -> TechResult:
    # Each window covers [i, i+4] heads and (i, i+4] transition targets.
    examples = []
    covered = longest = 0
    total = 0.0
    j = 0
    while j < len(windows):
        first = last = best = windows[j]
        best_mass = sum(share(best.start_index, best.start_index + 4))
        j += 1
        while j < len(windows) and windows[j].start_index <= last.start_index + 4:
            last = windows[j]
            mass = sum(share(last.start_index, last.start_index + 4))
            if mass > best_mass:
                best, best_mass = last, mass
            j += 1
        count = last.start_index - first.start_index + 5
        covered += count
        longest = max(longest, count)
        portion = min(1.0, sum(share(first.start_index, last.start_index + 4)))
        total += portion
        examples.append(TechExample(first.start_ms, last.end_ms, count, portion, best))
    coverage = covered / heads if heads else 0.0
    passes = (
        total >= RULE.min_difficulty
        and coverage >= RULE.min_coverage
        and (len(examples) >= 2 or longest >= RULE.sustained_heads)
    )
    examples.sort(key=lambda e: (-e.difficulty_share, e.start_ms))
    return TechResult(
        passes, min(1.0, total), coverage, len(examples), longest, tuple(examples[:3])
    )


def _configuration(game: GameplayReport) -> dict[str, object]:
    return dict(
        version=VERSION,
        rule=asdict(RULE),
        parser=game.parser_version,
        gameplay=game.algorithm_version,
        schema=game.reference_schema,
        geometry_revision=game.geometry_upstream_revision,
        package=game.geometry_package_version,
        mods=game.mods,
        clock_rate=game.clock_rate,
        attribution=skill_difficulty.configuration(),
    )


def local_windows(game: GameplayReport, objects: tuple[GameplayObject, ...]) -> list[TechWindow]:
    """Keep offsets in the original sequence, even across spinners and breaks."""
    sliders = {s.object_index: s for s in game.sliders}
    found = []
    for i in range(len(game.transitions) - 3):
        match = _window(i, game.transitions[i : i + 4], sliders, objects)
        if match:
            found.append(match)
    return found


def measure_tech(
    beatmap: ParsedBeatmap,
    objects: tuple[GameplayObject, ...],
    movement: tuple[EngineMovement, ...],
    profile: skill_difficulty.StrainProfile,
    *,
    upstream_revision: str,
    package_version: str,
) -> TechReport:
    """Return both linked candidates without altering the catalogue snapshot."""
    game = measure_gameplay(
        beatmap,
        objects,
        movement,
        upstream_revision=upstream_revision,
        package_version=package_version,
    )
    return summarize_tech(game, objects, profile, local_windows(game, objects))


def summarize_tech(
    game: GameplayReport,
    objects: tuple[GameplayObject, ...],
    profile: skill_difficulty.StrainProfile,
    found: list[TechWindow],
) -> TechReport:
    config = _configuration(game)
    identity = canonical_sha256(
        {"source_sha256": game.source_sha256, "configuration": config}
    ).hex()
    heads = game.summary.total_circles + game.summary.total_sliders
    if heads < 5:
        empty = TechResult(False, 0.0, 0.0, 0, 0, ())
        return TechReport(game.source_sha256, identity, config, empty, empty)
    share = skill_difficulty.interval_shares(tuple(o.time_ms for o in objects), profile)
    return TechReport(
        game.source_sha256,
        identity,
        config,
        _summary(found, heads, share),
        _summary([w for w in found if w.slider_tech], heads, share),
    )
