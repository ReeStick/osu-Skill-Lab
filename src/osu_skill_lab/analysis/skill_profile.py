"""Whole-map roles for training search. Raw model confidence never contributes to load."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from osu_skill_lab.analysis import map_skills as ms
from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan
from osu_skill_lab.analysis.skill_difficulty import StrainProfile, interval_shares

VERSION = "training-profile/1"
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
