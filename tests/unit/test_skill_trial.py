import pytest

from osu_skill_lab.analysis import skill_candidates as sc
from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.skill_trial import TAGS, consistency, steadiness, trial_roles
from tests.unit.test_skill_candidates import step


def test_two_mild_spikes_are_ok_but_not_one_huge_spike() -> None:
    levels = [1.0] * 150
    for i in [3, 11]:
        levels[i * 10 : i * 10 + 10] = [1.3] * 10
    result = steadiness(levels)
    assert result and result.qualifies and result.spikes == 2
    assert result.steady_fraction == pytest.approx(13 / 15)
    levels[70:80] = [1.3] * 10
    result = steadiness(levels)
    assert result and not result.qualifies
    result = steadiness([1.0] * 149 + [2.1])
    assert result and not result.qualifies
    assert steadiness([1.0] * 59) is None
    assert steadiness([0.0] * 120) is None


def test_each_third_must_be_representative_and_breaks_are_not_filler() -> None:
    result = steadiness([0.5] * 30 + [1.0] * 120)
    assert result and result.steady_fraction == 0.8 and not result.qualifies
    times = [0.0] + [400.0 * i for i in range(1, 81) if i <= 30 or i > 50]
    peaks = tuple([1.0] * 30 + [0.0] * 20 + [1.0] * 30)
    result = consistency(times, StrainProfile(peaks, peaks, 2, 2, 400))
    assert result and result.qualifies and result.blocks == 6
    with pytest.raises(ValueError):
        consistency(times, StrainProfile(peaks, (), 2, 2, 400))


def test_turns_and_exit_velocity_vs_pure_tempo_changes() -> None:
    assert not sc.anti_aim([step(t) for t in (75, 150, 75, 150)])
    assert sc.anti_aim([step(160, 4, angle) for angle in (0, 15, 145, 30)])
    assert sc.anti_aim([step(120, d) for d in (1, 5, 1, 5)])
    assert sc.alternate_cadence([step(150)] * 7)
    assert not sc.alternate_cadence([step(t) for t in (80, 160, 100, 170, 160, 240, 100)])
    assert sc.trial_finger_control([step(t) for t in (75, 150, 75, 150)])
    slow = [step(t) for t in (125, 250, 375, 125)]
    assert sc.rhythm(slow) and not sc.trial_finger_control(slow)


def test_attributes_do_not_cancel_pattern_or_ability() -> None:
    assert len(set(TAGS)) == 13
    assert not set(TAGS) & {"flow aim", "rhythm", "aim control"}
    assert trial_roles(
        {
            "consistency": 1,
            "tech": 0.21,
            "jumps": 0.3,
            "streams": 0.1,
            "alternate": 0.2,
            "anti aim": 0.1,
        }
    ) == {
        "consistency": "primary",
        "tech": "primary",
        "jumps": "primary",
        "streams": "secondary",
        "alternate": "primary",
        "anti aim": "primary",
    }
    with pytest.raises(ValueError):
        trial_roles({"flow aim": 0.9})


def test_alternate_reserves_transitions_but_not_the_rest_of_the_map() -> None:
    from math import ceil
    from unittest.mock import Mock

    from osu_skill_lab.analysis.parser import parse_osu
    from osu_skill_lab.analysis.visual_context import HeadContext
    from tests.unit.test_gameplay import circle_input, synthetic

    first = [(x, 150, 1000 + i * 150) for i, x in enumerate((50, 85, 285, 320, 120, 155, 355, 185))]
    later = [(x, 150, 4000 + i * 110) for i, x in enumerate((50, 85, 285, 320, 120))]

    def detect(points: list[tuple[int, int, int]]) -> set[str]:
        data, objects, moves = circle_input(points)
        report = synthetic(data, objects, moves)
        size = ceil(points[-1][2] / 400) - ceil(points[1][2] / 400) + 1
        profile = StrainProfile((1,) * size, (1,) * size, 2, 2, 400)
        heads = tuple(
            Mock(
                spec=HeadContext,
                object_index=i,
                preempt_ms=600,
                visible_other_heads=0,
                overlapping_other_heads=0,
                overlapping_slider_traces=0,
                overlapping_slider_tails=0,
            )
            for i in range(len(points))
        )
        return {
            r.tag
            for r in sc.measure(parse_osu(data), report, objects, (), heads, profile, compact=True)
        }

    assert "alternate" in detect(first)
    assert "anti aim" not in detect(first)
    assert {"anti aim", "alternate"} <= detect(first + later)
