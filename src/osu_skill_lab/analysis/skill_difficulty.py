"""Section-based attribution of the pinned NoMod difficulty calculation."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from itertools import accumulate
from math import ceil, isfinite, log10, pow
from struct import pack, unpack

from osu_skill_lab.analysis.difficulty import DIFFICULTY_CONFIGURATION
from osu_skill_lab.analysis.map_skills import KINDS, merged_intervals
from osu_skill_lab.analysis.pattern_candidates import PatternSpan

SECTION_MS = 400
DECAY = 0.9
REDUCED_BASELINE = 0.75
AIM_REDUCED = 10
SPEED_REDUCED = 5
PERFORMANCE_EXPONENT = 1.1


def configuration() -> dict[str, object]:
    return {
        "version": "difficulty-attribution/1",
        "difficulty": asdict(DIFFICULTY_CONFIGURATION),
        "section_ms": SECTION_MS,
        "decay": DECAY,
        "reduced_baseline": REDUCED_BASELINE,
        "aim_reduced": AIM_REDUCED,
        "speed_reduced": SPEED_REDUCED,
        "performance_exponent": PERFORMANCE_EXPONENT,
        "allocation": "section-targets-uniform-empty-previous",
    }


@dataclass(frozen=True, slots=True)
class StrainProfile:
    aim: tuple[float, ...]
    speed: tuple[float, ...]
    aim_rating: float
    speed_rating: float
    section_ms: float


@dataclass(frozen=True, slots=True)
class SkillDifficulty:
    skill: str
    difficulty_share: float
    aim_share: float
    speed_share: float


def weighted_peaks(peaks: tuple[float, ...], reduced_count: int) -> list[float]:
    if not all(isfinite(p) and p >= 0 for p in peaks):
        raise ValueError("Invalid native strain peaks")
    ranked = sorted(((i, p) for i, p in enumerate(peaks) if p > 0), key=lambda x: -x[1])
    reduced = []
    for rank, (i, peak) in enumerate(ranked):
        if rank < reduced_count:
            # The pinned port rounds the initial rank fraction to f32.
            fraction = unpack("f", pack("f", rank / reduced_count))[0]
            peak *= REDUCED_BASELINE + (1 - REDUCED_BASELINE) * log10(1 + 9 * fraction)
        reduced.append((i, peak))
    reduced.sort(key=lambda x: (-x[1], x[0]))
    result = [0.0] * len(peaks)
    for rank, (i, peak) in enumerate(reduced):
        result[i] = peak * DECAY**rank
    return result


def _performance_mass(rating: float) -> float:
    if not isfinite(rating) or rating < 0:
        raise ValueError("Invalid difficulty rating")
    return pow((5 * max(1.0, rating / 0.0675) - 4) ** 3 / 100_000, PERFORMANCE_EXPONENT)


def interval_shares(
    times: tuple[float, ...], profile: StrainProfile
) -> Callable[[int, int], tuple[float, float]]:
    """Build an in-memory lookup of aim/speed mass for targets in (start, end]."""
    if (
        len(times) < 2
        or profile.section_ms != SECTION_MS
        or any(b < a for a, b in zip(times, times[1:], strict=False))
    ):
        raise ValueError("Invalid difficulty section alignment")
    first_end = ceil(times[1] / SECTION_MS) * SECTION_MS
    count = ceil((times[-1] - first_end) / SECTION_MS) + 1
    if count <= 0 or len(profile.aim) != count or len(profile.speed) != count:
        raise ValueError("Native strain section count mismatch")
    aim_weights = weighted_peaks(profile.aim, AIM_REDUCED)
    speed_weights = weighted_peaks(profile.speed, SPEED_REDUCED)
    aim_sum, speed_sum = sum(aim_weights), sum(speed_weights)
    aim_mass = _performance_mass(profile.aim_rating) if aim_sum else 0.0
    speed_mass = _performance_mass(profile.speed_rating) if speed_sum else 0.0
    total = aim_mass + speed_mass
    aim_scale = aim_mass / (total * aim_sum) if aim_sum else 0.0
    speed_scale = speed_mass / (total * speed_sum) if speed_sum else 0.0
    targets: list[list[int]] = [[] for _ in range(count)]
    for index, timestamp in enumerate(times[1:], 1):
        targets[max(0, ceil((timestamp - first_end) / SECTION_MS))].append(index)
    aim = [0.0] * len(times)
    speed = [0.0] * len(times)
    previous = 1
    for index, heads in enumerate(targets):
        # Empty sections retain decayed strain from the last target.
        if heads:
            previous = heads[-1]
        else:
            heads = [previous]
        for head in heads:
            aim[head] += aim_weights[index] * aim_scale / len(heads)
            speed[head] += speed_weights[index] * speed_scale / len(heads)
    aim_prefix = list(accumulate(aim, initial=0.0))
    speed_prefix = list(accumulate(speed, initial=0.0))

    def share(start: int, end: int) -> tuple[float, float]:
        if not 0 <= start < end < len(times):
            raise ValueError("Pattern interval outside difficulty input")
        # Do not attribute the entrance transition from outside the pattern.
        return (
            aim_prefix[end + 1] - aim_prefix[start + 1],
            speed_prefix[end + 1] - speed_prefix[start + 1],
        )

    return share


def attribute_difficulty(
    times: tuple[float, ...], spans: tuple[PatternSpan, ...], profile: StrainProfile
) -> tuple[tuple[PatternSpan, ...], tuple[SkillDifficulty, ...]]:
    """Attribute the union of transitions in each family, including its subtypes."""
    if not spans:
        return (), ()
    share = interval_shares(times, profile)
    results = []
    for kind in KINDS:
        intervals = merged_intervals(spans, kind)
        if intervals:
            contributions = [share(start, end) for start, end in intervals]
            a = min(1.0, sum(x[0] for x in contributions))
            s = min(1.0, sum(x[1] for x in contributions))
            results.append(SkillDifficulty(kind, min(1.0, a + s), a, s))
    enriched = tuple(
        replace(span, difficulty_share=min(1.0, sum(share(span.start_index, span.end_index))))
        for span in spans
    )
    return enriched, tuple(results)
