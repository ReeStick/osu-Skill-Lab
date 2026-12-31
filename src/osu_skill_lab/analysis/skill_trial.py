"""Experimental NoMod taxonomy. Keep old review labels and their predictions intact."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import ceil, hypot, sqrt
from statistics import mean, median

from osu_skill_lab.analysis import map_skills as ms
from osu_skill_lab.analysis.skill_difficulty import SECTION_MS, StrainProfile
from osu_skill_lab.analysis.skill_profile import TAXONOMY, Role, role

VERSION = "compact-skills/2"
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


def trial_roles(scores: Mapping[str, float]) -> dict[str, Role]:
    """Tech and Consistency have their own acceptance tests, outside the two rankings."""
    if not scores.keys() <= set(TAGS):
        raise ValueError("Unknown trial skill")
    definitions = {
        tag: ms.SkillDefinition("pattern" if tag in PATTERNS else "ability")
        for tag in (*PATTERNS, *ABILITIES)
    }
    leaders = ms.select_leaders(
        scores, ms.MIN_PERCENT / 100, ms.LEADER_GAP_PERCENT / 100, definitions
    )
    return {tag: role(tag in leaders or tag in INDEPENDENT, value) for tag, value in scores.items()}
