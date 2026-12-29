"""Experimental Tech evidence in three phrases around a difficulty peak."""

from dataclasses import asdict, dataclass
from itertools import pairwise
from math import atan2, hypot, pi

from osu_skill_lab.analysis import skill_difficulty, tech
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.gameplay import GameplayObject, GameplayReport

VERSION = "macro-tech/1"
PHRASE = 8
SPAN = 3 * PHRASE
STRIDE = 4


@dataclass(frozen=True, slots=True)
class MacroRule:
    max_gap_ms: int = 500
    peak_multiple: float = 1.5
    interval_match_ratio: float = 1.22
    angle_change_deg: int = 60
    min_difference: float = 0.50
    min_shape_difference: float = 0.38
    min_events: int = 10
    min_center_events: int = 3
    min_phrase_events: int = 2
    min_turn_changes: int = 6
    min_rhythm_changes: int = 6
    min_slider_events: int = 4
    min_spatial_events: int = 12
    spatial_difference: float = 0.55
    min_local_windows: int = 5
    min_local_phrases: int = 2
    min_center_mass: float = 0.15
    min_center_steps: int = 16


RULE = MacroRule()
ANGLE = RULE.angle_change_deg * pi / 180


@dataclass(frozen=True, slots=True)
class Repetition:
    closest_period: int
    mismatch: float
    shape_mismatch: float
    rhythm_mismatch: float


@dataclass(frozen=True, slots=True)
class MacroExample:
    start_index: int
    start_ms: float
    end_ms: float
    peak_start_ms: float
    peak_end_ms: float
    peak_share: float
    peak_multiple: float
    repetition: Repetition
    phrase_events: tuple[int, ...]
    turn_changes: int
    rhythm_changes: int
    shaped_sliders: int
    slider_speed_changes: int
    local_windows: int
    signals: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MacroReport:
    identity_sha256: str
    configuration: dict[str, object]
    is_candidate: bool
    difficulty_share: float
    peak_transitions: int
    matching_windows: int
    examples: tuple[MacroExample, ...]


@dataclass(frozen=True, slots=True)
class TechComparison(tech.TechReport):
    macro_tech: MacroReport


@dataclass(frozen=True, slots=True)
class _Step:
    interval: float
    spacing: float
    speed: float
    turn: float | None
    slider: bool
    slider_speed: float
    shaped: bool


def _steps(game: GameplayReport, objects: tuple[GameplayObject, ...]) -> list[_Step | None]:
    sliders = {s.object_index: s for s in game.sliders}
    out: list[_Step | None] = []
    previous = None
    for i, t in enumerate(game.transitions):
        if "spinner" in (t.from_kind, t.to_kind) or not 0 < t.onset_interval_ms <= RULE.max_gap_ms:
            previous = None
            out.append(None)
            continue
        a, b = objects[i], objects[i + 1]
        x, y = b.x - a.end_x, b.y - a.end_y
        direction = atan2(y, x) if hypot(x, y) >= a.radius else None
        turn = direction - previous if direction is not None and previous is not None else None
        previous = direction
        spacing, velocity = tech.jump_motion(t)
        slider = sliders.get(i)
        speed = 0.0
        shaped = False
        if slider is not None:
            speed = slider.traversal_velocity_radii_per_second or 0
            shaped = tech.shaped_slider(slider, a)
        out.append(
            _Step(t.onset_interval_ms, spacing, velocity, turn, slider is not None, speed, shaped)
        )
    return out


def _diff(a: float, b: float, ratio: float, floor: float = 0) -> bool:
    return max(a, b) >= max(floor, ratio * min(a, b))


def _spacing(a: _Step, b: _Step) -> bool:
    return _diff(a.spacing, b.spacing, tech.RULE.spacing_ratio, tech.RULE.min_spacing)


def _slider_change(a: _Step, b: _Step) -> bool:
    return _diff(
        a.slider_speed, b.slider_speed, tech.RULE.slider_speed_ratio, tech.RULE.peak_velocity
    )


def _angle(x: float) -> float:
    return abs((x + pi) % (2 * pi) - pi)


def _repetition(steps: list[_Step]) -> Repetition:
    """Compare adjacent motifs in either orientation, with independent rhythm/shape scores."""
    best = shape = rhythm = 1.0
    period = 2
    for lag in range(2, SPAN // 2 + 1):
        direct = mirror = timing = joint = reflected = 0
        # The turn of the first step may use a head outside the 25-head window.
        for j in range(lag + 1, SPAN):
            a, b = steps[j - lag], steps[j]
            dt = _diff(a.interval, b.interval, RULE.interval_match_ratio)
            normal = flipped = (
                _spacing(a, b)
                or a.slider != b.slider
                or a.shaped != b.shaped
                or _slider_change(a, b)
            )
            if not normal and a.turn is not None and b.turn is not None:
                normal = _angle(a.turn - b.turn) >= ANGLE
                flipped = _angle(a.turn + b.turn) >= ANGLE
            direct += normal
            mirror += flipped
            timing += dt
            joint += dt or normal
            reflected += dt or flipped
        count = SPAN - 1 - lag
        mismatch = min(joint, reflected) / count
        if mismatch < best:
            best, period = mismatch, lag
        shape = min(shape, min(direct, mirror) / count)
        rhythm = min(rhythm, timing / count)
    return Repetition(period, best, shape, rhythm)


def _example(
    i: int,
    objects: tuple[GameplayObject, ...],
    steps: list[_Step],
    local: set[int],
    mass: float,
    multiple: float,
) -> MacroExample | None:
    counts = [0, 0, 0]
    turns = rhythm = 0
    for j, (a, b) in enumerate(pairwise(steps), 1):
        speed = _diff(a.speed, b.speed, tech.RULE.velocity_ratio, tech.RULE.peak_velocity)
        turn = (
            j > 1
            and a.turn is not None
            and b.turn is not None
            and abs(_angle(a.turn) - _angle(b.turn)) >= ANGLE
        )
        turns += turn
        rhythm += _diff(a.interval, b.interval, tech.RULE.rhythm_ratio)
        if (
            (speed and (_spacing(a, b) or turn))
            or b.shaped
            or (a.slider and b.slider and _slider_change(a, b))
        ):
            counts[j // PHRASE] += 1
    if (
        sum(counts) < RULE.min_events
        or counts[1] < RULE.min_center_events
        or min(counts) < RULE.min_phrase_events
    ):
        return None
    rep = _repetition(steps)
    if rep.mismatch < RULE.min_difference or rep.shape_mismatch < RULE.min_shape_difference:
        return None
    sliders = [s for s in steps if s.slider]
    changes = sum(_slider_change(a, b) for a, b in pairwise(sliders))
    shaped = sum(s.shaped for s in sliders)
    # A legacy witness spans four transitions. Count only witnesses inside this window.
    witnesses = [offset in local for offset in range(i, i + SPAN - 4 + 1)]
    active = sum(any(witnesses[j : j + PHRASE - 3]) for j in range(0, SPAN, PHRASE))
    signals = []
    if (
        sum(witnesses) >= RULE.min_local_windows
        and active >= RULE.min_local_phrases
        and any(witnesses[PHRASE - 2 : 2 * PHRASE - 1])
    ):
        signals.append("local_control")
    if shaped + changes >= RULE.min_slider_events:
        signals.append("slider_control")
    if turns >= RULE.min_turn_changes:
        if rhythm >= RULE.min_rhythm_changes:
            signals.append("rhythm_and_turns")
        if sum(counts) >= RULE.min_spatial_events and rep.shape_mismatch >= RULE.spatial_difference:
            signals.append("shape_control")
    if not signals:
        return None
    return MacroExample(
        i,
        objects[i].time_ms,
        objects[i + SPAN].time_ms,
        objects[i + PHRASE].time_ms,
        objects[i + 2 * PHRASE].time_ms,
        mass,
        multiple,
        rep,
        tuple(counts),
        turns,
        rhythm,
        shaped,
        changes,
        sum(witnesses),
        tuple(signals),
    )


def compare_tech(
    game: GameplayReport,
    objects: tuple[GameplayObject, ...],
    profile: skill_difficulty.StrainProfile,
) -> TechComparison:
    """Report the frozen local classifier and the experimental macro rule side by side."""
    if game.mods or game.clock_rate != 1.0:
        raise ValueError("Macro Tech supports NoMod only")
    windows = tech.local_windows(game, objects)
    baseline = tech.summarize_tech(game, objects, profile, windows)
    local = {w.start_index for w in windows}
    config: dict[str, object] = dict(
        version=VERSION,
        rule=asdict(RULE),
        phrase_steps=PHRASE,
        stride=STRIDE,
        local_version=tech.VERSION,
        center_allocation="union-transition-targets",
    )
    identity = canonical_sha256(
        {"baseline": baseline.identity_sha256, "configuration": config}
    ).hex()
    steps = _steps(game, objects)
    n = len(steps)
    matches = []
    selected: set[int] = set()
    difficulty = 0.0
    if n >= SPAN:
        share = skill_difficulty.interval_shares(tuple(o.time_ms for o in objects), profile)
        for i in range(0, n - SPAN + 1, STRIDE):
            start = i + PHRASE
            mass = sum(share(start, start + PHRASE))
            multiple = mass * n / PHRASE
            if multiple < RULE.peak_multiple:
                continue
            segment = [s for s in steps[i : i + SPAN] if s is not None]
            if len(segment) != SPAN:
                continue
            found = _example(i, objects, segment, local, mass, multiple)
            if found:
                matches.append(found)
                selected.update(range(start, start + PHRASE))
        difficulty = min(1.0, sum(sum(share(j, j + 1)) for j in sorted(selected)))
    examples: list[MacroExample] = []
    for example in sorted(matches, key=lambda x: (-x.peak_share, x.start_index)):
        if all(abs(example.start_index - e.start_index) >= SPAN for e in examples):
            examples.append(example)
            if len(examples) == 3:
                break
    macro = MacroReport(
        identity,
        config,
        difficulty >= RULE.min_center_mass and len(selected) >= RULE.min_center_steps,
        difficulty,
        len(selected),
        len(matches),
        tuple(examples),
    )
    return TechComparison(
        baseline.source_sha256,
        baseline.identity_sha256,
        baseline.configuration,
        baseline.tech,
        baseline.slider_tech,
        macro,
    )
