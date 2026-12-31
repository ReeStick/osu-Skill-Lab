"""Experimental NoMod taxonomy. Keep old review labels and their predictions intact."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import ceil, hypot, log2, sqrt
from statistics import mean, median

from osu_skill_lab.analysis import map_skills as ms
from osu_skill_lab.analysis.gameplay import Transition
from osu_skill_lab.analysis.skill_difficulty import SECTION_MS, StrainProfile
from osu_skill_lab.analysis.skill_profile import TAXONOMY, Role, role

VERSION = "compact-skills/3"
PATTERNS = TAXONOMY["patterns"]
ABILITIES = ("anti aim", "precision", *TAXONOMY["tapping"], "reading")
INDEPENDENT = ("tech", "consistency")
TAGS = (*PATTERNS, *ABILITIES, *INDEPENDENT)


@dataclass(frozen=True, slots=True)
class Consistency:
    blocks: int
    steady_fraction: float
    spikes: int
    peak_ratio: float
    section_peak_ratio: float
    qualifies: bool


def steadiness(levels: Sequence[float]) -> Consistency | None:
    """Compare equally sized blocks of active sections. Include the entire tail."""
    n = len(levels)
    count = n // 10
    if count < 6:
        return None
    # A short valley within a phrase should not hide recurring hard movement.
    blocks = []
    for i in range(count):
        window = sorted(levels[n * i // count : n * (i + 1) // count])
        blocks.append(window[3 * len(window) // 4])
    baseline = median(blocks)
    if baseline <= 0:
        return None
    ratios = [v / baseline for v in blocks]
    steady = [0.8 <= r <= 1.2 for r in ratios]
    fraction = mean(steady)
    thirds = [mean(steady[count * i // 3 : count * (i + 1) // 3]) for i in range(3)]
    spikes = sum(r > 1.2 for r in ratios)
    peak, extreme = max(ratios), max(levels) / baseline
    qualifies = (
        fraction >= 0.8 and min(thirds) >= 0.6 and spikes <= 2 and peak <= 1.35 and extreme <= 1.55
    )
    return Consistency(count, fraction, spikes, peak, extreme, qualifies)


def consistency(times: Sequence[float], profile: StrainProfile) -> Consistency | None:
    """Local intensity before ranking peaks. No transitions are invented during breaks."""
    if len(times) < 2:
        return None
    origin = ceil(times[1] / SECTION_MS)
    active = sorted({ceil(t / SECTION_MS) - origin for t in times[1:]})
    if (
        profile.section_ms != SECTION_MS
        or len(profile.aim) != len(profile.speed)
        or active[-1] + 1 != len(profile.aim)
        or active[0] < 0
    ):
        raise ValueError("Invalid trial strain alignment")

    def scale(peaks: Sequence[float]) -> float:
        ordered = sorted(peaks[i] for i in active)
        return ordered[int(0.9 * len(ordered))] or ordered[-1] or 1.0

    aim, speed = scale(profile.aim), scale(profile.speed)
    return steadiness(
        [
            hypot(
                profile.aim_rating * sqrt(profile.aim[i] / aim),
                profile.speed_rating * sqrt(profile.speed[i] / speed),
            )
            for i in active
        ]
    )


@dataclass(frozen=True, slots=True)
class Repetition:
    windows: int
    rhythm: float
    pattern: float

    @property
    def qualifies(self) -> bool:
        return self.windows >= 60 and self.rhythm >= 0.70 and self.pattern >= 0.50


def repetition(moves: Sequence[Transition]) -> Repetition:
    """Five-head motifs recurring in all thirds, invariant to rotation and mirroring."""
    signatures = []
    for i in range(len(moves) - 3):
        part = moves[i : i + 4]
        if any(
            "spinner" in (t.from_kind, t.to_kind) or not 0 < t.onset_interval_ms <= 500
            for t in part
        ):
            continue
        rhythm = tuple((round(4 * log2(t.onset_interval_ms / 100)), t.to_kind) for t in part)
        spacing = tuple(
            0 if d < 2 else 1 if d < 4 else 2 for d in (t.head_spacing_radii or 0 for t in part)
        )
        signatures.append((rhythm, spacing))
    n = len(signatures)
    if n < 3:
        return Repetition(n, 0.0, 0.0)

    def coverage(spatial: bool) -> float:
        counts = [
            Counter(
                pair if spatial else pair[0] for pair in signatures[n * k // 3 : n * (k + 1) // 3]
            )
            for k in range(3)
        ]
        common = set(counts[0]).intersection(*counts[1:])
        return min(sum(part[key] for key in common) / part.total() for part in counts)

    return Repetition(n, coverage(False), coverage(True))


def trial_roles(scores: Mapping[str, float], eligible: set[str] | None = None) -> dict[str, Role]:
    """Tech and Consistency have their own acceptance tests, outside the two rankings."""
    if not scores.keys() <= set(TAGS):
        raise ValueError("Unknown trial skill")
    # Exclude secondary-only signals before computing the two maxima. A weak
    # ubiquitous attribute must never push a real leader out of its group.
    candidates = set(scores) if eligible is None else eligible
    if not candidates <= scores.keys():
        raise ValueError("Missing trial evidence")
    independent = set(INDEPENDENT)
    if eligible is not None:
        # Temporal shares and the map-wide small-target constraint aren't
        # comparable with peak-weighted movement. Each has its own strict gate.
        independent.update(("finger control", "stamina", "precision"))
    definitions = {
        tag: ms.SkillDefinition("pattern" if tag in PATTERNS else "ability")
        for tag in (*PATTERNS, *ABILITIES)
        if tag in candidates - independent
    }
    leaders = ms.select_leaders(
        scores, ms.MIN_PERCENT / 100, ms.LEADER_GAP_PERCENT / 100, definitions
    )
    return {
        tag: role(
            tag in leaders
            or (tag in candidates & independent and value >= ms.MIN_PERCENT / 100 - 1e-12),
            value,
        )
        for tag, value in scores.items()
    }
