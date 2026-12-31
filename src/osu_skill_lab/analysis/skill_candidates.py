"""Experimental NoMod evidence. These windows never enter the production tag registry."""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from math import atan2, exp, hypot, log2, pi
from statistics import median

from osu_skill_lab.analysis import map_skills as ms
from osu_skill_lab.analysis.gameplay import GameplayObject, GameplayReport, Transition
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.skill_difficulty import StrainProfile, interval_shares
from osu_skill_lab.analysis.skill_profile import TAXONOMY, FamilyLoad, Role, peak_share, role
from osu_skill_lab.analysis.visual_context import HeadContext, VisualObject

VERSION = "skill-candidates/1"
DIVISORS = (1, 2, 3, 4, 6, 8, 12, 16)
NAMES = ("sliders", *TAXONOMY["aim"], *TAXONOMY["tapping"], *TAXONOMY["reading"])


@dataclass(frozen=True, slots=True)
class Evidence:
    tag: str
    difficulty_share: float
    aim_share: float
    speed_share: float
    peak_share: float
    note_coverage: float
    episodes: int
    longest_notes: int


@dataclass(frozen=True, slots=True)
class Step:
    dt: float
    distance: float
    velocity: float
    turn: float | None
    slider_exit: bool
    precision: bool
    beat_ms: float | None
    division: Fraction | None


def division(dt: float, beat: float) -> Fraction | None:
    if min(dt, beat) <= 0:
        return None
    options = (Fraction(max(1, round(dt * d / beat)), d) for d in DIVISORS)
    best = min(options, key=lambda x: (abs(float(x) * beat - dt), x.denominator))
    return best if abs(float(best) * beat - dt) <= max(2, dt * 0.05) else None


def _step(t: Transition, radius: float, beat: float | None) -> Step | None:
    if t.onset_interval_ms <= 0 or "spinner" in (t.from_kind, t.to_kind):
        return None
    dt = t.onset_interval_ms
    distance = t.head_spacing_radii
    elapsed: float | None = dt
    slider = t.from_kind == "slider"
    if slider:
        engine = t.engine
        distance = (
            None
            if engine.minimum_jump_distance_r50 is None
            else engine.minimum_jump_distance_r50 / 50
        )
        elapsed = engine.minimum_jump_time_ms
    if distance is None or elapsed is None or elapsed <= 0:
        return None
    v = 1000 * distance / elapsed
    precision = radius <= 27 and v >= 10 and log2(1 + distance / 2) * 1000 / elapsed >= 10
    return Step(
        dt,
        distance,
        v,
        t.signed_circle_turn_deg,
        slider,
        precision,
        beat,
        division(dt, beat) if beat else None,
    )


def _ratio(a: float, b: float) -> float:
    return max(a, b) / min(a, b) if min(a, b) > 0 else 1.0


def speed(dt: Sequence[float]) -> bool:
    return sum(d * 12 <= 1000 for d in dt) >= 3 and sum(dt) * 12 <= 4000


def finger_control(dt: Sequence[float]) -> bool:
    fast = sum(d <= 100 for d in dt)
    if not fast:
        return False
    if fast >= 2 and sum(_ratio(a, b) >= 1.5 for a, b in pairwise(dt)) >= 2:
        return True
    return any(
        a >= 1.25 * b and b >= 1.25 * c or c >= 1.25 * b and b >= 1.25 * a
        for a, b, c in zip(dt, dt[1:], dt[2:], strict=False)
    )


def rhythm(steps: Sequence[Step]) -> bool:
    movement = large = tempo = 0
    for a, b in pairwise(steps):
        change = _ratio(a.dt, b.dt)
        if a.beat_ms and b.beat_ms and a.beat_ms != b.beat_ms:
            tempo += change >= 1.25
        elif a.division and b.division:
            change = _ratio(float(a.division), float(b.division))
        movement += change >= 1.25
        large += change >= 1.5
    divisions = [s.division for s in steps]
    if tempo >= 2:
        return True
    if divisions[2:] == divisions[:-2]:
        return False
    rare = sum(d is None or d.denominator in {3, 6, 12} for d in divisions)
    return (movement >= 2 and len(set(divisions) - {None}) >= 3) or (large >= 2 and rare >= 2)


def alternate(steps: Sequence[Step]) -> bool:
    dt = [x.dt for x in steps]
    rate = 1000 * len(dt) / sum(dt)
    if not 5.5 <= rate < 8 or median(s.velocity for s in steps) < 12:
        return False
    regular = all(abs(d / dt[0] - 1) <= 0.05 for d in dt)
    return (regular and median(s.distance for s in steps) >= 2.5) or sum(
        _ratio(a, b) >= 1.25 for a, b in pairwise(dt)
    ) >= 2


def aim_control(steps: Sequence[Step]) -> bool:
    if median(s.velocity for s in steps) < 8:
        return False
    changes = 0
    exit_change = False
    for a, b in pairwise(steps):
        if (
            abs(a.velocity - b.velocity) < 0.35 * max(a.velocity, b.velocity)
            or max(a.velocity, b.velocity) == 0
        ):
            continue
        changes += max(_ratio(a.dt, b.dt), _ratio(a.distance, b.distance)) >= 1.5
        exit_change |= (a.slider_exit and a.velocity >= 12) or (b.slider_exit and b.velocity >= 12)
    if changes >= 2 or (
        exit_change and sum(s.slider_exit and s.velocity >= 12 for s in steps) >= 2
    ):
        return True
    # The first turn would reach outside this window.
    for i in (1, 2):
        first, second = steps[i].turn, steps[i + 1].turn
        if (
            first is not None
            and second is not None
            and min(abs(first), abs(second)) <= 30
            and max(abs(first), abs(second)) >= 90
            and min(s.velocity for s in steps[i - 1 : i + 2]) >= 8
        ):
            return True
    return False


def anti_aim(steps: Sequence[Step]) -> bool:
    """A forced change of movement. A rhythm change alone is insufficient."""
    if median(s.velocity for s in steps) < 12 or not aim_control(steps):
        return False
    turns = [abs(s.turn) for s in steps[1:] if s.turn is not None]
    corrections = sum(
        _ratio(a.distance, b.distance) >= 1.5
        and abs(a.velocity - b.velocity) >= 0.35 * max(a.velocity, b.velocity)
        for a, b in pairwise(steps)
    )
    return (
        (len(turns) >= 2 and max(turns) >= 105 and max(turns) - min(turns) >= 70)
        or corrections >= 2
        or sum(s.slider_exit and s.velocity >= 12 for s in steps) >= 2
    )


def alternate_cadence(steps: Sequence[Step]) -> bool:
    """Keep a sustained pulse or a recurring long/short figure."""
    dt = [s.dt for s in steps]
    typical = median(dt)
    return sum(abs(t / typical - 1) <= 0.05 for t in dt) * 3 >= 2 * len(dt) or all(
        abs(a / b - 1) <= 0.05 for a, b in zip(dt, dt[2:], strict=False)
    )


def trial_finger_control(steps: Sequence[Step]) -> bool:
    dt = [s.dt for s in steps]
    if sum(t <= 100 for t in dt) * 2 < len(dt):
        return False
    # Rhythm can corroborate an irregular phrase only under real tapping pressure.
    changes = sum(_ratio(a, b) >= 1.5 for a, b in pairwise(dt))
    return (finger_control(dt) and changes >= 3) or (changes >= 2 and rhythm(steps))


def flow_aim(steps: Sequence[Step]) -> bool:
    turns = [s.turn for s in steps[1:] if s.turn is not None]
    distances = [s.distance for s in steps]
    if (
        len(turns) != 3
        or sum(s.dt for s in steps) * 6 > 4000
        or median(distances) < 1.5
        or median(s.velocity for s in steps) < 12
    ):
        return False
    arc = [t for t in turns if abs(t) >= 15]
    return (median(map(abs, turns)) <= 60 and sum(abs(t) >= 90 for t in turns) <= 1) or (
        len(arc) >= 2
        and max(map(abs, arc)) <= 90
        and min(arc) * max(arc) > 0
        and max(distances) <= 2 * min(distances)
    )


def reading(head: HeadContext, step: Step | None) -> bool:
    visible = head.visible_other_heads
    return (
        head.preempt_ms >= 900
        and visible >= 6
        and head.visible_opacity_sum >= 4
        or visible >= 8
        and head.overlapping_other_heads >= 1
        or head.preempt_ms <= 450
        and step is not None
        and step.velocity >= 12
        or head.overlapping_other_heads >= 2
        and head.maximum_individual_overlap_fraction >= 0.25
        or head.overlapping_slider_traces >= 2
        or head.overlapping_slider_tails >= 1
        and visible >= 3
    )


def curved(obj: VisualObject) -> bool:
    path = obj.slider_path
    if not path or len(path) < 3:
        return False
    chord = hypot(path[-1][0] - path[0][0], path[-1][1] - path[0][1])
    length = turn = 0.0
    prev: float | None = None
    for (x, y), (u, v) in pairwise(path):
        dist = hypot(u - x, v - y)
        if not dist:
            continue
        angle = atan2(v - y, u - x)
        if prev is not None:
            turn += abs((angle - prev + pi) % (2 * pi) - pi)
        prev = angle
        length += dist
    return length >= 1.4 * chord and turn >= pi / 2


def stamina(steps: Sequence[Step | None], intervals: Sequence[float]) -> list[bool]:
    tap = aim = 0.0
    result = []
    for step, elapsed in zip(steps, intervals, strict=True):
        if step is None:
            decay = exp(-elapsed / 2000) if elapsed > 0 else 0.0
            tap *= decay
            aim *= decay
            result.append(False)
            continue
        decay = exp(-step.dt / 2000)
        taps = min(3.0, max(0.0, 100 / step.dt - 0.5))
        move = min(3.0, max(0.0, step.velocity / 12 - 0.5))
        tap = tap * decay + taps
        aim = aim * decay + move
        result.append((tap >= 10 and taps > 0) or (aim >= 10 and move > 0))
    return result


def measure(
    beatmap: ParsedBeatmap,
    game: GameplayReport,
    objects: tuple[GameplayObject, ...],
    paths: tuple[VisualObject, ...],
    heads: tuple[HeadContext, ...],
    profile: StrainProfile,
    *,
    compact: bool = False,
) -> list[Evidence]:
    if game.mods or game.clock_rate != 1 or game.source_sha256 != beatmap.source_sha256:
        raise ValueError("Skill candidates require matching NoMod geometry")
    if len(objects) < ms.MIN_NOTES:
        return []
    times = tuple(o.time_ms for o in objects)
    red = sorted((t.time_ms, t.beat_length) for t in beatmap.timing_points if t.uninherited)
    offsets = [t for t, _ in red]
    steps: list[Step | None] = []
    for t in game.transitions:
        r = bisect_right(offsets, t.start_ms) - 1
        beat = red[r][1] if r >= 0 and (r + 1 == len(red) or red[r + 1][0] >= t.end_ms) else None
        steps.append(_step(t, objects[t.target_index].radius, beat))
    energy = stamina(steps, [t.onset_interval_ms for t in game.transitions])
    dense = {
        h.object_index
        for h in heads
        if reading(h, steps[h.object_index - 1] if h.object_index else None)
    }
    sliders = {s.object_index for s in game.sliders}
    demanding = {
        s.object_index
        for s in game.sliders
        if s.path_length_radii >= 3
        and (
            s.span_count >= 2
            or (
                s.traversal_velocity_radii_per_second is not None
                and s.traversal_velocity_radii_per_second >= 12
            )
            or curved(paths[s.object_index])
        )
    }
    hits: dict[str, list[tuple[int, int]]] = {k: [] for k in NAMES}

    awkward: list[int] = []
    if compact:
        hits["anti aim"] = []

    def add(key: str, start: int, end: int) -> None:
        intervals = hits[key]
        if intervals and intervals[-1][1] >= start:
            a, b = intervals[-1]
            intervals[-1] = (a, max(b, end))
        else:
            intervals.append((start, end))

    for start in range(len(steps) - 3):
        end = start + 4
        indices = range(start, end + 1)
        window = game.transitions[start:end]
        if sum(i in sliders for i in indices) >= 3 and all(
            t.onset_interval_ms > 0
            and 0 <= t.tail_gap_ms <= 500
            and steps[t.target_index - 1] is not None
            for t in window
        ):
            jumps = sum(
                t.engine.minimum_jump_distance_r50 is not None
                and t.engine.minimum_jump_time_ms is not None
                and t.engine.minimum_jump_time_ms > 0
                and "slider" in (t.from_kind, t.to_kind)
                and 20 * t.engine.minimum_jump_distance_r50 >= 12 * t.engine.minimum_jump_time_ms
                for t in window
            )
            if sum(i in demanding for i in indices) >= 2 or jumps >= 2:
                add("sliders", start, end)
        run: list[Step] = []
        for j in range(start, min(start + 11, len(steps))):
            step = steps[j]
            if step is None or step.dt > 500:
                break
            run.append(step)
        if len(run) < 4:
            continue
        four = run[:4]
        dt = [s.dt for s in run]
        if compact:
            if anti_aim(four):
                awkward.append(start)
        else:
            if aim_control(four):
                add("aim control", start, end)
            if flow_aim(four):
                add("flow aim", start, end)
        if sum(s.precision for s in four) >= 3:
            add("precision", start, end)
        if speed(dt[:4]):
            add("speed", start, end)
        if sum(i in dense for i in indices) >= 3:
            add("reading", start, end)
        if (
            start > 0
            and all(energy[start - 1 : end])
            and (median(1000 / s.dt for s in four) >= 8 or median(s.velocity for s in four) >= 10)
        ):
            add("stamina", start, end)
        for length in range(4, min(8, len(run)) + 1):
            if compact:
                if trial_finger_control(run[:length]):
                    add("finger control", start, start + length)
            else:
                if finger_control(dt[:length]):
                    add("finger control", start, start + length)
                if rhythm(run[:length]):
                    add("rhythm", start, start + length)
        for length in range(7, len(run) + 1):
            if alternate(run[:length]) and (not compact or alternate_cadence(run[:length])):
                add("alternate", start, start + length)

    # Assign Alternate first, then retain only intact five-head windows.
    if compact:
        reserved = {i for a, b in hits["alternate"] for i in range(a, b)}
        for start in awkward:
            if reserved.isdisjoint(range(start, start + 4)):
                add("anti aim", start, start + 4)

    share = interval_shares(times, profile)
    result = []
    for tag, intervals in hits.items():
        if not intervals:
            continue
        parts = [share(a, b) for a, b in intervals]
        aim = sum(a for a, _ in parts)
        tap = sum(b for _, b in parts)
        counts = [b - a + 1 for a, b in intervals]
        result.append(
            Evidence(
                tag,
                min(1, aim + tap),
                aim,
                tap,
                peak_share(times, intervals, share),
                sum(counts) / len(heads),
                len(intervals),
                max(counts),
            )
        )
    return sorted(result, key=lambda r: -r.difficulty_share)


def candidate_roles(
    families: Sequence[FamilyLoad], evidence: Sequence[Evidence]
) -> dict[str, Role]:
    """Shadow ranking only. Macro Tech keeps its own independent decision rule."""
    scores = {m.tag: m.difficulty_share for m in families}
    scores.update({m.tag: m.difficulty_share for m in evidence})
    definitions = {
        tag: ms.SkillDefinition("pattern" if tag in TAXONOMY["patterns"] else "ability")
        for tag in scores
    }
    leaders = ms.select_leaders(
        scores, ms.MIN_PERCENT / 100, ms.LEADER_GAP_PERCENT / 100, definitions
    )
    return {tag: role(tag in leaders, share) for tag, share in scores.items()}
