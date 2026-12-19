"""Score-dependent results with an explicit lazer scenario and difficulty identity."""

from dataclasses import asdict, dataclass
from datetime import datetime

from osu_skill_lab.analysis.difficulty import canonical_sha256

PERFORMANCE_VERSION = "osu-performance/1"


@dataclass(frozen=True, slots=True)
class ScoreScenario:
    great: int
    ok: int
    meh: int
    miss: int
    max_combo: int
    large_tick_hit: int
    large_tick_miss: int
    slider_tail_hit: int

    def __post_init__(self) -> None:
        if any(type(n) is not int or not 0 <= n <= 2**31 - 1 for n in asdict(self).values()):
            raise ValueError("Score scenario requires nonnegative integer statistics")


@dataclass(frozen=True, slots=True)
class PerformanceValues:
    total_pp: float
    aim_pp: float
    speed_pp: float
    accuracy_pp: float
    flashlight_pp: float
    reading_pp: float
    effective_miss_count: float


@dataclass(frozen=True, slots=True)
class PerformanceSnapshot:
    identity_sha256: str
    difficulty_identity_sha256: str
    schema_version: str
    scenario: ScoreScenario
    accuracy: float
    maximum_great: int
    maximum_large_ticks: int
    maximum_slider_tails: int
    values: PerformanceValues
    computed_at: datetime


def performance_identity(difficulty_identity: str, scenario: ScoreScenario) -> str:
    return canonical_sha256(
        {
            "difficulty_identity_sha256": difficulty_identity,
            "schema_version": PERFORMANCE_VERSION,
            "scenario": asdict(scenario),
        }
    ).hex()
