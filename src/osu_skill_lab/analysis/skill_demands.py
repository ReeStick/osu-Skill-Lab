"""Compact NoMod evidence. Separate recognition from eligibility for a leading role."""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from math import degrees
from statistics import median

from osu_skill_lab.analysis import skill_candidates as sc
from osu_skill_lab.analysis.gameplay import GameplayObject, GameplayReport, Transition
from osu_skill_lab.analysis.map_skills import MIN_NOTES
from osu_skill_lab.analysis.models import TimingPoint
from osu_skill_lab.analysis.skill_difficulty import StrainProfile, interval_shares
from osu_skill_lab.analysis.skill_profile import peak_share
from osu_skill_lab.analysis.visual_context import HeadContext

VERSION = "skill-demands/2"
Interval = tuple[int, int]


@dataclass(slots=True)
class Windows:
    # Each interval covers transitions [start,end), i.e. heads [start,end].
    all_hits: list[Interval] = field(default_factory=list)
    strong_hits: list[Interval] = field(default_factory=list)

    def add(self, start: int, end: int, strong: bool) -> None:
        if end - start < MIN_NOTES - 1:
            raise ValueError("Short demand window")
        for intervals in (self.all_hits, self.strong_hits) if strong else (self.all_hits,):
            intervals.append((start, end))

    def merge(self) -> None:
        # Rhythm changes and group boundaries are found in separate passes.
        for intervals in (self.all_hits, self.strong_hits):
            merged: list[Interval] = []
            for start, end in sorted(intervals):
                if merged and merged[-1][1] >= start:
                    lo, hi = merged[-1]
                    merged[-1] = lo, max(hi, end)
                else:
                    merged.append((start, end))
            intervals[:] = merged


@dataclass(frozen=True, slots=True)
class Demand:
    tag: str
    share: float
    strong_share: float
    note_coverage: float
    episodes: int
    longest_notes: int
    peak_share: float
    eligible: bool


def tapping_runs(moves: Sequence[Transition]) -> list[tuple[int, list[float]]]:
    """Only onset times and spinner boundaries. Sliders contribute one press."""
    runs: list[tuple[int, list[float]]] = []
    for i, t in enumerate(moves):
        if "spinner" in (t.from_kind, t.to_kind) or not 0 < t.onset_interval_ms <= 500:
            continue
        if not runs or runs[-1][0] + len(runs[-1][1]) != i:
            runs.append((i, []))
        runs[-1][1].append(t.onset_interval_ms)
    return runs


def stamina(dt: Sequence[float], start: int, hits: Windows) -> None:
    """A sustained dense run or close bursts. Long gaps allow recovery."""
    # At 10 taps/s, 24 and 48 transitions represent ~2.4 and ~4.8 s.
    # Require sustained short intervals even when there are frequent bursts.
    for i in range(len(dt) - 23):
        short = dt[i : i + 24]
        if max(short) > 325 or sum(short) > 24 * 118 or sum(t <= 110 for t in short) < 16:
            continue
        hits.add(start + i, start + i + 24, False)
        long = dt[i : i + 48]
        if len(long) != 48 or max(long) > 325:
            continue
        fast = sum(t <= 110 for t in long)
        # Repeated, unequal groups require re-accenting even at a lower mean rate.
        lengths = burst_lengths(long)
        irregular = len(lengths) >= 4 and len(set(lengths[1:-1])) >= 2
        if fast >= 32 and sum(long) <= 48 * (115 if irregular else 106):
            hits.add(start + i, start + i + 48, True)


def burst_lengths(dt: Sequence[float]) -> list[int]:
    groups: list[int] = []
    count = 0
    for d in dt:
        if d <= 115:
            count += 1
        elif count:
            groups.append(count + 1)
            count = 0
    if count:
        groups.append(count + 1)
    return groups


def tempo_boundaries(times: Sequence[float], points: Sequence[TimingPoint]) -> set[int]:
    """Only real changes of beat length. Ignore SV lines and meter resets."""
    red = sorted((p.time_ms, p.beat_length) for p in points if p.uninherited)
    return {bisect_left(times, t) for (_, a), (t, b) in pairwise(red) if sc._ratio(a, b) >= 1.1}


def finger_control(
    dt: Sequence[float], start: int, slider: set[int], hits: Windows, tempo: set[int]
) -> None:
    """Use only the onset grid and head kind. Never use SV, holds or movement."""
    # Compare complete fast groups, not partial bursts cut by a rolling window.
    groups: list[Interval] = []
    i = 0
    while i < len(dt):
        if dt[i] > 115:
            i += 1
            continue
        j = i + 1
        while j < len(dt) and dt[j] <= 115:
            j += 1
        groups.append((i, j))
        i = j
    for i in range(len(dt) - 3):
        part = dt[i : i + 4]
        if max(part) > 250 or min(part) > 180:
            continue
        # A change in the actual beat grid matters even without a red line.
        # Ignore rounding jitter and ordinary halving/doubling of note values.
        ratios = [sc._ratio(x, y) for x, y in pairwise(part)]
        changes = sum(1.20 <= x <= 1.8 or x >= 2.3 for x in ratios)
        if start + i + 2 in tempo and ratios[1] >= 1.1 and ratios[0] <= 1.06 and ratios[2] <= 1.06:
            hits.add(start + i, start + i + 4, True)
        elif changes and sum(d <= 180 for d in part) >= 3:
            stable_pairs = sc._ratio(*part[:2]) <= 1.06 and sc._ratio(*part[2:]) <= 1.06
            hits.add(start + i, start + i + 4, changes >= 2 or stable_pairs)
        # A slider feeding a triple is unlike repeated triples on the same grid.
        if start + i in slider and 115 < part[0] <= 250 and max(part[1:3]) <= 115 and part[3] > 115:
            hits.add(start + i, start + i + 4, True)
    for k, (i, j) in enumerate(groups):
        if k + 1 >= len(groups):
            break
        a, b = groups[k + 1]
        if a != j + 1 or dt[j] > 250 or max(j - i, b - a) > 8:
            continue
        if k + 2 < len(groups):
            c, d = groups[k + 2]
            if c == b + 1 and dt[b] <= 250 and d - c <= 8 and len({j - i, b - a, d - c}) == 3:
                hits.add(start + i, start + d, True)
                continue
        if j - i != b - a:
            hits.add(start + i, start + b, False)


def uncomfortable(moves: Sequence[Transition]) -> tuple[bool, bool]:
    """Wide interior angles and snap distance corrections at comparable timing."""
    distances = [(m.engine.minimum_jump_distance_r50 or 0) / 50 for m in moves]
    angles = [
        degrees(m.engine.angle_rad)
        if m.engine.angle_rad is not None
        else 180 - abs(m.signed_circle_turn_deg)
        if m.signed_circle_turn_deg is not None
        else 0
        for m in moves[1:]
    ]
    corrections = wide = combined = 0
    for i, angle in enumerate(angles):
        a, b = distances[i : i + 2]
        x, y = moves[i : i + 2]
        if (
            min(a, b) < 1.5
            or max(a, b) < 4
            or sc._ratio(x.onset_interval_ms, y.onset_interval_ms) > 1.25
        ):
            continue
        changed = sc._ratio(a, b) >= 1.55
        corrections += changed
        wide += angle >= 110
        combined += changed and angle >= 110
    return (
        combined > 0 or corrections >= 2 or wide >= 2,
        combined > 0 and (corrections >= 2 or wide >= 2 or max(angles) - min(angles) >= 65),
    )


def alternating(moves: Sequence[Transition]) -> tuple[bool, bool]:
    """Intermediate pulse with flow or a sequence of deliberate corrections."""
    dt = [t.onset_interval_ms for t in moves]
    if not 125 <= sum(dt) / len(dt) <= 182 or max(dt) > 250:
        return False, False
    pulse = sum(116 <= t <= 190 for t in dt)
    if pulse < 4 and not all(sc._ratio(x, y) <= 1.06 for x, y in zip(dt, dt[2:], strict=False)):
        return False, False
    distances = [(t.engine.minimum_jump_distance_r50 or 0) / 50 for t in moves]
    if median(distances) < 1.75 or median(distances) > 6:
        return False, False
    # Ordinary regular back-and-forth jumps do not by themselves imply Alternate.
    angles = [degrees(t.engine.angle_rad) for t in moves[1:] if t.engine.angle_rad is not None]
    flow = sum(a >= 100 for a in angles) >= 4 and median(distances) <= 4.5
    control = (
        len(angles) >= 4
        and max(angles) - min(angles) >= 65
        and sum(sc._ratio(a, b) >= 1.5 for a, b in pairwise(distances)) >= 2
    )
    if not (flow or control):
        return False, False
    return True, pulse >= 5 or (pulse >= 3 and control)


def reading(head: HeadContext) -> tuple[bool, bool]:
    low = head.preempt_ms >= 900 and head.visible_other_heads >= 5 and head.visible_opacity_sum >= 3
    # Consecutive stream heads routinely touch. Require a later note to
    # cover the current one, or a more complex intersection of slider paths.
    overlap = (
        (head.nearest_overlapping_onset_delta_ms or 0) >= 200
        and head.maximum_individual_overlap_fraction >= 0.25
        and head.overlapping_opacity_sum >= 0.5
    )
    traces = head.overlapping_slider_traces >= 2 and (
        head.overlapping_slider_traces > head.overlapping_slider_tails or overlap
    )
    return low or overlap or traces, low or traces or (overlap and head.visible_other_heads >= 4)


def sliders(speeds: Sequence[float]) -> tuple[bool, bool]:
    if len(speeds) < 2:
        return False, False
    # Absolute traversal speed in playfield pixels/s, independent of CS.
    changes = sum(max(x, y) >= 500 and sc._ratio(x, y) >= 1.6 for x, y in pairwise(speeds))
    fast = sum(s >= 900 for s in speeds)
    return fast >= 1 or changes >= 1, fast >= 2 or changes >= 1


def measure(
    game: GameplayReport,
    heads: Sequence[HeadContext],
    cs: float,
    times: tuple[float, ...],
    profile: StrainProfile,
    objects: Sequence[GameplayObject],
    points: Sequence[TimingPoint],
) -> list[Demand]:
    if game.mods or game.clock_rate != 1 or len(times) != len(game.transitions) + 1:
        raise ValueError("Expected aligned NoMod gameplay")
    if len(times) < MIN_NOTES:
        return []
    moves = game.transitions
    hits = {
        k: Windows()
        for k in (
            "stamina",
            "finger control",
            "sliders",
            "alternate",
            "anti aim",
            "precision",
            "reading",
            "speed",
        )
    }
    context = {h.object_index: reading(h) for h in heads}
    slider = {s.object_index for s in game.sliders}
    velocities = {
        i: 1000 * o.slider.path_distance_px / o.slider.span_duration_ms
        for i, o in enumerate(objects)
        if o.slider and o.slider.path_distance_px >= 70 and o.slider.span_duration_ms > 0
    }
    tempo = tempo_boundaries(times, points)
    pressure = [0.0] * len(moves)
    for start, dt in tapping_runs(moves):
        for j, t in enumerate(dt):
            pressure[start + j] = 100 / max(40, t)
        stamina(dt, start, hits["stamina"])
        # Group comparisons can begin before simple subdivision changes.
        finger_control(dt, start, slider, hits["finger control"], tempo)
        for j in range(len(dt) - 3):
            i = start + j
            part = moves[i : i + 4]
            idx = range(i, i + 5)
            if sc.speed(dt[j : j + 4]):
                hits["speed"].add(i, i + 4, True)
            possible, strong = sliders([velocities[k] for k in idx if k in velocities])
            if possible:
                hits["sliders"].add(i, i + 4, strong)
            if sum(context[k][0] for k in idx) >= 2:
                hits["reading"].add(i, i + 4, sum(context[k][1] for k in idx) >= 2)
            if cs >= 5.3:
                count = sum((t.engine.minimum_jump_distance_r50 or 0) >= 100 for t in part)
                if count >= 2:
                    hits["precision"].add(i, i + 4, cs >= 6 and count >= 3)
            if max(dt[j : j + 4]) <= 300:
                possible, strong = uncomfortable(part)
                if possible:
                    hits["anti aim"].add(i, i + 4, strong)
            if j + 7 <= len(dt):
                possible, strong = alternating(moves[i : i + 7])
                if possible:
                    hits["alternate"].add(i, i + 7, strong)

    share = interval_shares(times, profile)
    total = sum(pressure)

    def timing(a: int, b: int) -> tuple[float, float]:
        return 0.0, sum(pressure[a:b]) / total if total else 0.0

    result = []
    for tag, windows in hits.items():
        if not windows.all_hits:
            continue
        windows.merge()
        mass = timing if tag in {"finger control", "stamina"} else share
        value = min(1.0, sum(sum(mass(a, b)) for a, b in windows.all_hits))
        strict = min(1.0, sum(sum(mass(a, b)) for a, b in windows.strong_hits))
        counts = [b - a + 1 for a, b in windows.all_hits]
        coverage = sum(counts) / len(heads)
        # A local strong example cannot promote a map full of weaker examples.
        eligible = strict >= max(0.1, value * 0.5) - 1e-12
        if tag in {"alternate", "anti aim", "reading", "sliders", "speed"}:
            eligible &= coverage >= 0.10
        if tag == "precision":
            eligible &= coverage >= 0.5
        if tag == "finger control":
            eligible &= strict >= 0.2
        result.append(
            Demand(
                tag,
                value,
                strict,
                coverage,
                len(counts),
                max(counts),
                peak_share(times, windows.all_hits, mass),
                eligible,
            )
        )
    return sorted(result, key=lambda r: -r.share)
