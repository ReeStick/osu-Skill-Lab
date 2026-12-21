from dataclasses import replace
from math import sqrt

import pytest

from osu_skill_lab.analysis.map_skills import select_leaders
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.analysis.skill_difficulty import (
    StrainProfile,
    attribute_difficulty,
    weighted_peaks,
)
from osu_skill_lab.infrastructure.difficulty_engine import calculate_strain_profile
from tests.unit.test_difficulty import fixture


def span(kind: str, start: int, end: int) -> PatternSpan:
    from typing import cast

    from osu_skill_lab.analysis.pattern_candidates import Kind

    return PatternSpan(
        cast(Kind, kind),
        start,
        end,
        start * 100,
        end * 100,
        end - start + 1,
        10,
        100,
        None,
        None,
        0,
        2,
        2,
        100,
        0,
    )


def test_short_hard_pattern_dominates_long_easy_pattern() -> None:
    # First 16 transitions occupy low-strain sections. Five hard
    # notes span the final highly ranked section.
    times = tuple(float(i * 100) for i in range(21))
    easy = span("jump", 0, 15)
    hard = span("stream", 16, 20)
    profile = StrainProfile((1, 1, 1, 1, 100), (1, 1, 1, 1, 100), 3, 3, 400)
    enriched, contributions = attribute_difficulty(times, (easy, hard), profile)
    scores = {s.skill: s.difficulty_share for s in contributions}
    assert scores["stream"] > 0.8
    assert scores["jump"] < 0.1
    assert select_leaders(scores, 0.1, 0.1) == {"stream"}
    assert enriched[1].difficulty_share == pytest.approx(scores["stream"])


def test_overlap_counted_once_and_component_shares() -> None:
    times = tuple(float(i * 100) for i in range(9))
    profile = StrainProfile((10, 100), (0, 0), 4, 0, 400)
    first = span("stream", 0, 4)
    second = span("spaced_stream", 4, 8)
    enriched, shares = attribute_difficulty(times, (first, second, second), profile)
    by_kind = {s.skill: s for s in shares}
    assert by_kind["stream"].difficulty_share == pytest.approx(1.0)
    assert by_kind["stream"].aim_share == pytest.approx(1.0)
    assert by_kind["stream"].speed_share == 0
    assert by_kind["spaced_stream"].difficulty_share == enriched[1].difficulty_share
    assert sum(s.difficulty_share or 0 for s in enriched) > 1


def test_empty_sections_and_exact_boundary() -> None:
    profile = StrainProfile((10, 5, 1, 0), (0, 0, 0, 0), 2, 0, 400)
    # Target at 800 belongs to the first section, and the empty two
    # intermediate sections retain strain from that target.
    times = (700.0, 800.0, 2000.0, 2000.0, 2000.0)
    _, shares = attribute_difficulty(times, (span("jump", 0, 4),), profile)
    assert shares[0].difficulty_share == pytest.approx(1.0)
    with pytest.raises(ValueError, match="section count"):
        attribute_difficulty(times, (span("jump", 0, 4),), replace(profile, aim=(1,)))


def test_weighted_peaks_are_reordered_after_reduction() -> None:
    assert weighted_peaks((0, 100, 99), 10)[0] == 0
    weights = weighted_peaks((100, 99), 10)
    assert weights[1] > weights[0]
    assert all(value >= 0 for value in weights)


@pytest.mark.parametrize("name", ["series", "jumps", "slider_transition"])
def test_weighted_peaks_reconstruct_native_component_ratings(name: str) -> None:
    data = fixture(name)
    beatmap = parse_osu(data)
    assert beatmap.difficulty.approach_rate == 9
    od = beatmap.difficulty.overall_difficulty
    profile = calculate_strain_profile(data, beatmap)
    # NoMod AR 9 has no AR scaling. These are the OD multipliers
    # from the pinned engine's rating.rs, independent of attribution.
    aim = sqrt(sum(weighted_peaks(profile.aim, 10))) * 0.0675 * (0.98 + od**2 / 2500) ** (1 / 3)
    speed = sqrt(sum(weighted_peaks(profile.speed, 5))) * 0.0675 * (0.95 + od**2 / 750) ** (1 / 3)
    assert aim == pytest.approx(profile.aim_rating, abs=1e-8)
    assert speed == pytest.approx(profile.speed_rating, abs=1e-8)
