from dataclasses import replace
from math import ceil, radians
from unittest.mock import Mock

import pytest

from osu_skill_lab.analysis import skill_demands as sd
from osu_skill_lab.analysis.gameplay import Transition
from osu_skill_lab.analysis.models import TimingPoint
from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.skill_trial import repetition, trial_roles
from osu_skill_lab.analysis.visual_context import HeadContext
from tests.unit.test_gameplay import circle_input, synthetic


def moves(distances: list[int], angle: int, interval: int = 150) -> tuple[Transition, ...]:
    raw, objects, engines = circle_input(
        [(50 + 100 * (i % 2), 100, 1000 + i * interval) for i in range(len(distances) + 1)]
    )
    movement = tuple(
        replace(e, minimum_jump_distance_r50=d * 50, angle_rad=radians(angle) if i else None)
        for i, (e, d) in enumerate(zip(engines, distances, strict=True))
    )
    return synthetic(raw, objects, movement).transitions


def test_stamina_requires_sustained_tapping_and_recovers() -> None:
    def detect(dt: list[float]) -> sd.Windows:
        hits = sd.Windows()
        sd.stamina(dt, 0, hits)
        hits.merge()
        return hits

    assert not detect([150.0] * 200).all_hits
    assert not detect([75.0] * 12).all_hits
    assert not detect(([90.0] * 30 + [450.0]) * 4).strong_hits
    assert detect([90.0] * 50).strong_hits == [(0, 50)]
    varying = [85.0, 170.0, 85.0, 85.0, 85.0, 85.0, 170.0, 85.0, 85.0, 170.0]
    assert detect(varying * 8).strong_hits


def test_groups_divisions_tempo_and_slider_triples() -> None:
    def detect(dt: list[float], slider: bool = False, tempo: bool = False) -> bool:
        hits = sd.Windows()
        sd.finger_control(dt, 0, {0} if slider else set(), hits, {2} if tempo else set())
        return bool(hits.strong_hits)

    assert detect([80, 160, 80, 80, 80, 80, 160, 80, 80])  # 2 -> 5 -> 3
    assert detect([90, 90, 60, 60])
    assert not detect([80, 80, 160] * 5)
    assert detect([160, 80, 80, 160], slider=True)
    assert not detect([160, 80, 80, 160])
    assert detect([90, 90, 80, 80], tempo=True)
    assert not detect([90, 90, 80, 80])
    red = TimingPoint(0, 360, 4, True, 0, 1)
    assert sd.tempo_boundaries(
        [0, 90, 180, 260, 340],
        [
            red,
            replace(red, time_ms=90, beat_length=-50, uninherited=False),
            replace(red, time_ms=180, beat_length=320),
        ],
    ) == {2}


def head(index: int = 0, /, **changes: float) -> HeadContext:
    values = dict(
        object_index=index,
        preempt_ms=450,
        visible_other_heads=10,
        visible_opacity_sum=5,
        nearest_overlapping_onset_delta_ms=None,
        overlapping_opacity_sum=0,
        maximum_individual_overlap_fraction=0,
        overlapping_slider_traces=0,
        overlapping_slider_tails=0,
    )
    return Mock(spec=HeadContext, **{**values, **changes})


def test_reading_checks_occlusion_or_low_ar_not_high_ar_or_stream_contacts() -> None:
    assert sd.reading(head()) == (False, False)
    assert sd.reading(head(preempt_ms=1000)) == (True, True)
    overlap = dict(maximum_individual_overlap_fraction=0.6, overlapping_opacity_sum=1.0)
    assert sd.reading(head(nearest_overlapping_onset_delta_ms=90, **overlap)) == (False, False)
    assert sd.reading(head(nearest_overlapping_onset_delta_ms=320, **overlap)) == (True, True)
    assert sd.reading(head(overlapping_slider_traces=2)) == (True, True)


def test_slider_speed_or_abrupt_speed_change() -> None:
    assert sd.sliders([500, 500, 500]) == (False, False)
    assert sd.sliders([700, 950]) == (True, False)
    assert sd.sliders([950, 950]) == (True, True)
    assert sd.sliders([400, 720]) == (True, True)


def test_alternate_needs_flow_or_control_and_intermediate_rate() -> None:
    assert sd.alternating(moves([3] * 7, 140)) == (True, True)
    assert sd.alternating(moves([3] * 7, 140, 80)) == (False, False)
    assert sd.alternating(moves([3] * 7, 140, 220)) == (False, False)
    assert sd.alternating(moves([6] * 7, 0)) == (False, False)


def test_anti_aim_and_alternate_can_have_independent_evidence() -> None:
    seq = moves([2, 5, 2, 5, 2, 5, 2], 150)
    assert sd.uncomfortable(seq[:4]) == (True, True)
    assert sd.alternating(seq) == (True, True)
    assert not sd.uncomfortable(moves([2, 5, 2, 5], 40))[1]
    assert not sd.uncomfortable(moves([5] * 4, 170))[1]


def test_consistency_requires_recurring_rhythm_and_spacing_in_every_third() -> None:
    phrase = moves([2, 5] * 20, 120)
    assert repetition(phrase * 3).qualifies
    changed = tuple(replace(t, head_spacing_radii=7) for t in phrase)
    contrasting = repetition(phrase + changed + phrase)
    assert contrasting.rhythm == 1 and not contrasting.qualifies
    assert not repetition(phrase + moves([2] * 40, 120, 90) + phrase).qualifies


def test_secondary_only_evidence_cannot_shift_the_gap() -> None:
    scores = {
        "alternate": 0.3,
        "reading": 0.8,
        "consistency": 0.92,
        "precision": 0.8,
        "anti aim": 0.2,
    }
    assert trial_roles(scores, {"alternate", "anti aim", "precision"}) == {
        "alternate": "primary",
        "reading": "secondary",
        "consistency": "secondary",
        "precision": "primary",
        "anti aim": "primary",
    }
    with pytest.raises(ValueError):
        trial_roles(scores, {"speed"})


def test_tapping_is_invariant_to_geometry_and_precision_responds_to_cs() -> None:
    times = [1000]
    for d in [90, 90, 60, 60] * 20:
        times.append(times[-1] + d)

    def detect(distance: int, cs: float) -> dict[str, sd.Demand]:
        raw, objects, engines = circle_input(
            [(50 + distance * (i % 2), 100, t) for i, t in enumerate(times)]
        )
        game = synthetic(
            raw, objects, tuple(replace(e, minimum_jump_distance_r50=distance) for e in engines)
        )
        count = ceil(times[-1] / 400) - ceil(times[1] / 400) + 1
        profile = StrainProfile((1.0,) * count, (1.0,) * count, distance, 1, 400)
        return {
            v.tag: v
            for v in sd.measure(
                game, [head(i) for i in range(len(times))], cs, tuple(times), profile, objects, []
            )
        }

    small = detect(150, 6.5)
    ordinary = detect(10, 4)
    for name in ("finger control", "stamina"):
        assert ordinary[name] == small[name] and small[name].eligible
    assert small["precision"].eligible
    assert "precision" not in detect(150, 4)
    assert not detect(150, 5.5)["precision"].eligible
    assert "precision" not in detect(10, 6.5)
