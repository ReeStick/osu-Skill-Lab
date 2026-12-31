import json
import os
from fractions import Fraction
from pathlib import Path

import pytest

from osu_skill_lab.analysis import skill_candidates as sc
from osu_skill_lab.analysis.gameplay import measure_gameplay
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.skill_profile import ACTIVE, TAXONOMY, distribution
from osu_skill_lab.cli import main
from tests.unit.test_gameplay import circle_input
from tests.unit.test_skill_difficulty import span


def step(dt: float, distance: float = 3, turn: float = 15) -> sc.Step:
    return sc.Step(
        dt, distance, 1000 * distance / dt, turn, False, False, 500, sc.division(dt, 500)
    )


def test_shared_load_and_common_peak() -> None:
    times = tuple(float(i * 400) for i in range(22))
    profile = StrainProfile(tuple(0.7**i for i in range(21)), (0.0,) * 21, 3, 4, 400)
    a = span("jump", 0, 10)
    b = span("burst", 5, 15)
    dist = distribution(times, (a, b, span("linear_jump", 0, 10)), profile)
    assert 0 < dist.shared_share < dist.covered_share < 1
    assert dist.unmatched_share + dist.covered_share == pytest.approx(1)
    assert dist.aim_share + dist.speed_share == pytest.approx(1)
    assert dist.peak_share + dist.outside_peak_share == pytest.approx(1)
    assert dist.effects["jumps"].remaining_share == pytest.approx(0)
    assert dist.effects["bursts"].remaining_role == "primary"
    assert dist.effects["jumps"].remaining_role is None


def test_peak_consuming_whole_map_has_no_residual_decision() -> None:
    profile = StrainProfile((1,), (1,), 3, 4, 400)
    dist = distribution((0.0, 100.0, 200.0, 300.0, 400.0), (span("jump", 0, 4),), profile)
    assert dist.peak_share == pytest.approx(1)
    assert dist.effects["jumps"].remaining_share is None
    assert dist.effects["jumps"].remaining_role is None
    assert distribution((), (), profile).effects == {}


def test_models_are_separate_and_cover_taxonomy() -> None:
    assert set(ACTIVE) | set(sc.NAMES) | {"tech"} == {t for tags in TAXONOMY.values() for t in tags}
    assert sc.speed([80] * 4)
    assert not sc.speed([80, 80, 80, 125])
    assert not sc.finger_control([80] * 6)
    assert sc.finger_control([75, 150, 75, 150])
    assert sc.finger_control([195, 150, 100, 100])
    assert not sc.rhythm([step(x) for x in [125, 250, 125, 250]])
    assert sc.rhythm([step(x) for x in [125, 250, 375, 125]])
    assert sc.division(167, 500) == Fraction(1, 3)
    assert sc.division(11, 500) is None
    assert sc.alternate([step(150)] * 7)
    assert not sc.alternate([step(125)] * 7)
    assert not sc.alternate([step(150, 1)] * 7)
    assert sc.aim_control([step(100, d) for d in (1, 5, 1, 5)])
    assert not sc.aim_control([step(100)] * 4)
    assert sc.flow_aim([step(100)] * 4)
    assert not sc.flow_aim([step(100, turn=160)] * 4)


def test_stamina_needs_repeated_load_and_recovers() -> None:
    steps = [step(60, 1)] * 30
    flags = sc.stamina([*steps, None, steps[0]], [60] * 30 + [20000, 60])
    assert not any(flags[:5])
    assert all(flags[20:30])
    assert not any(flags[-2:])


def test_precision_and_union_of_adjacent_windows() -> None:
    from dataclasses import replace

    from osu_skill_lab.analysis.visual_context import HeadContext

    data, objects, movement = circle_input([(80 + i * 60, 140, 1000 + 80 * i) for i in range(7)])
    objects = tuple(replace(o, radius=24.0) for o in objects)
    report = measure_gameplay(
        parse_osu(data), objects, movement, upstream_revision="test", package_version="test"
    )
    contexts = tuple(
        HeadContext(
            i,
            o.time_ms,
            "circle",
            950,
            300,
            0,
            7,
            5,
            5.0,
            0,
            0,
            0,
            0.0,
            0.0,
            None,
            None,
            0,
            0,
            0,
            0,
            None,
        )
        for i, o in enumerate(objects)
    )
    p = StrainProfile((1, 1), (1, 1), 2, 2, 400)
    result = {r.tag: r for r in sc.measure(parse_osu(data), report, objects, (), contexts, p)}
    for t in ("flow aim", "speed", "precision", "reading"):
        assert result[t].difficulty_share == pytest.approx(1)
        assert result[t].episodes == 1 and result[t].longest_notes == 7


def test_cli_candidates_are_opt_in(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL")
    data, _, _ = circle_input([(50 + i * 40, 140, 1000 + 80 * i) for i in range(8)])
    path = tmp_path / "fixture.osu"
    path.write_bytes(data)
    args = ["inspect-skills", str(path), "--reference-dll", dll]
    assert main(args) == 0
    base = json.loads(capsys.readouterr().out)
    assert main([*args, "--candidates"]) == 0
    trial = json.loads(capsys.readouterr().out)
    assert base["families"] == trial["families"]
    assert base["distribution"] == trial["distribution"]
    assert base["configuration_sha256"] != trial["configuration_sha256"]
    assert "candidate_roles" not in base
    assert trial["candidate_roles"]["speed"] == "primary"
    assert not trial["tech"]["is_candidate"]


def test_pattern_and_ability_leaders_compete_separately() -> None:
    from osu_skill_lab.analysis.skill_profile import FamilyLoad

    def evidence(name: str, share: float) -> sc.Evidence:
        return sc.Evidence(name, share, share, 0, share, 1, 1, 5)

    jumps = FamilyLoad("jumps", "primary", 0.2011, 0.2011, 0, 0.5, 1, 10, 0.1, 0.1011, ())
    assert sc.candidate_roles([jumps], []) == {"jumps": "primary"}
    assert sc.candidate_roles(
        [jumps],
        [
            evidence("sliders", 0.4415),
            evidence("speed", 0.2),
            evidence("rhythm", 0.1),
            evidence("precision", 0.0999),
        ],
    ) == {
        "sliders": "primary",
        "jumps": "secondary",
        "speed": "primary",
        "rhythm": "primary",
        "precision": "present",
    }
    assert sc.candidate_roles([], []) == {}


def test_rolling_peak_includes_equal_time_targets_but_not_right_boundary() -> None:
    from osu_skill_lab.analysis.skill_profile import peak_share

    times = (0.0, 100.0, 100.0, 4099.0, 4100.0)
    assert peak_share(times, [(0, 4)], lambda i, j: (0.25, 0)) == pytest.approx(0.75)


def test_missing_or_interrupted_windows_cannot_form_skills() -> None:
    from dataclasses import replace

    data, objects, movement = circle_input([(80 + i * 60, 140, 1000 + 80 * i) for i in range(5)])
    report = measure_gameplay(
        parse_osu(data), objects, movement, upstream_revision="test", package_version="test"
    )
    profile = StrainProfile((1, 1), (1, 1), 2, 2, 400)
    assert not sc.measure(parse_osu(data), report, objects[:4], (), (), profile)
    for invalid in [
        replace(report.transitions[2], from_kind="spinner"),
        replace(report.transitions[2], onset_interval_ms=0),
    ]:
        interrupted = replace(
            report, transitions=(*report.transitions[:2], invalid, report.transitions[3])
        )
        assert not sc.measure(parse_osu(data), interrupted, objects, (), (), profile)
