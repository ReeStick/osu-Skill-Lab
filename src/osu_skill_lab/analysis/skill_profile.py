"""Whole-map roles for training search. Raw model confidence never contributes to load."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from osu_skill_lab.analysis import map_skills as ms
from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan
from osu_skill_lab.analysis.skill_difficulty import StrainProfile, interval_shares

VERSION = "training-profile/2"
PEAK_MS = 4000
TAXONOMY = {
    "patterns": ("jumps", "streams", "bursts", "sliders"),
    "aim": ("aim control", "flow aim", "precision"),
    "tapping": ("speed", "stamina", "finger control", "alternate"),
    "reading": ("reading", "rhythm"),
    "combined": ("tech",),
}
ACTIVE: dict[str, Kind] = {"jumps": "jump", "streams": "stream", "bursts": "burst"}
Role = Literal["primary", "secondary", "present"]


def role(main: bool, share: float) -> Role:
    if main:
        return "primary"
    return "secondary" if share >= ms.MIN_PERCENT / 100 - 1e-12 else "present"


@dataclass(frozen=True, slots=True)
class FamilyLoad:
    tag: str
    role: Role
    difficulty_share: float
    aim_share: float
    speed_share: float
    note_coverage: float
    episodes: int
    longest_notes: int
    peak_share: float
    outside_peak_share: float
    subtypes: tuple[str, ...]


def peak_share(
    times: tuple[float, ...],
    intervals: list[tuple[int, int]],
    share: Callable[[int, int], tuple[float, float]],
) -> float:
    """Maximum attributed mass in a half-open rolling window, including disjoint runs."""
    from collections import deque

    window: deque[tuple[float, float]] = deque()
    total = peak = 0.0
    for start, end in intervals:
        for i in range(start + 1, end + 1):
            t = times[i]
            while window and t - window[0][0] >= PEAK_MS:
                total -= window.popleft()[1]
            mass = sum(share(i - 1, i))
            window.append((t, mass))
            total += mass
            peak = max(peak, total)
    return peak


def classify(
    times: tuple[float, ...],
    total_heads: int,
    spans: tuple[PatternSpan, ...],
    profile: StrainProfile,
) -> tuple[FamilyLoad, ...]:
    if not spans:
        return ()
    share = interval_shares(times, profile)
    measured = {s.skill: s for s in ms.summarize(spans, total_heads)}
    values = {}
    for kind in ACTIVE.values():
        if kind not in measured:
            continue
        intervals = ms.merged_intervals(spans, kind)
        parts = [share(a, b) for a, b in intervals]
        aim = sum(a for a, _ in parts)
        speed = sum(b for _, b in parts)
        mass = min(1.0, aim + speed)
        peak = min(mass, peak_share(times, intervals, share))
        values[kind] = (mass, aim, speed, peak)
    leaders = ms.select_leaders(
        {k: v[0] for k, v in values.items()}, ms.MIN_PERCENT / 100, ms.LEADER_GAP_PERCENT / 100
    )
    result = []
    for tag, kind in ACTIVE.items():
        if kind not in values:
            continue
        m = measured[kind]
        mass, aim, speed, peak = values[kind]
        result.append(
            FamilyLoad(
                tag,
                role(kind in leaders, mass),
                mass,
                aim,
                speed,
                m.coverage,
                m.sections,
                m.longest_notes,
                peak,
                mass - peak,
                tuple(k for k in ms.FAMILIES[kind] if k != kind and k in measured),
            )
        )
    return tuple(sorted(result, key=lambda r: -r.difficulty_share))


@dataclass(frozen=True, slots=True)
class PeakEffect:
    share_in_peak: float
    remaining_share: float | None
    remaining_role: Role | None


@dataclass(frozen=True, slots=True)
class LoadDistribution:
    aim_share: float
    speed_share: float
    covered_share: float
    shared_share: float
    unmatched_share: float
    peak_share: float
    outside_peak_share: float
    effects: dict[str, PeakEffect]


def distribution(
    times: tuple[float, ...], spans: tuple[PatternSpan, ...], profile: StrainProfile
) -> LoadDistribution:
    """Remove one common four-second peak from the attributed mass, not from SR.

    Every transition has exactly one weight, even with multiple matching families.
    Compute the maximum window ending on a target. Earlier windows win ties.
    """
    if len(times) < 2:
        return LoadDistribution(0, 0, 0, 0, 0, 0, 0, {})
    share = interval_shares(times, profile)
    aim, speed = share(0, len(times) - 1)
    weights = [0.0] + [sum(share(i - 1, i)) for i in range(1, len(times))]
    start = left = end = 1
    rolling = best = 0.0
    for i in range(1, len(times)):
        rolling += weights[i]
        while times[i] - times[left] >= PEAK_MS:
            rolling -= weights[left]
            left += 1
        if rolling > best + 1e-12:
            best, start, end = rolling, left, i
    hits = [0] * len(times)
    inside: dict[str, float] = {}
    outside: dict[str, float] = {}
    for kind in ACTIVE.values():
        inside[kind] = outside[kind] = 0.0
        for a, b in ms.merged_intervals(spans, kind):
            for i in range(a + 1, b + 1):
                hits[i] += 1
                if start <= i <= end:
                    inside[kind] += weights[i]
                else:
                    outside[kind] += weights[i]
    covered = sum(w for w, n in zip(weights, hits, strict=True) if n)
    shared = sum(w for w, n in zip(weights, hits, strict=True) if n > 1)
    residual = max(0.0, aim + speed - best)
    remaining = {k: v / residual for k, v in outside.items()} if residual > 1e-12 else {}
    leaders = ms.select_leaders(remaining, ms.MIN_PERCENT / 100, ms.LEADER_GAP_PERCENT / 100)
    effects = {
        tag: PeakEffect(
            inside[kind],
            remaining.get(kind),
            role(kind in leaders, remaining[kind]) if remaining.get(kind, 0) > 1e-12 else None,
        )
        for tag, kind in ACTIVE.items()
        if inside[kind] + outside[kind] > 0
    }
    return LoadDistribution(
        aim,
        speed,
        covered,
        shared,
        max(0.0, aim + speed - covered),
        min(aim + speed, best),
        residual,
        effects,
    )
