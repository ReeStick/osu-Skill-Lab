import json
import os
from itertools import accumulate
from math import ceil
from pathlib import Path

import pytest

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.tech import VERSION, TechReport, measure_tech
from osu_skill_lab.application.tech import inspect_tech
from osu_skill_lab.cli import main
from tests.reference.skill_controls import controls

from .test_difficulty import HEADER
from .test_gameplay import circle_input


def circles(
    intervals: list[int], *, regular_spacing: bool = False, no_strain: bool = False
) -> TechReport:
    xs = (40, 300) if regular_spacing else (40, 300, 330, 70)
    times = list(accumulate(intervals, initial=0))
    data, objects, movement = circle_input([(xs[i % len(xs)], 100, t) for i, t in enumerate(times)])
    count = ceil(times[-1] / 400) - ceil(times[1] / 400) + 1
    peaks = (0.0 if no_strain else 1.0,) * count
    return measure_tech(
        parse_osu(data),
        objects,
        movement,
        StrainProfile(peaks, peaks, 3.0, 3.0, 400),
        upstream_revision="synthetic",
        package_version="synthetic",
    )


GROUP = [90, 240, 100, 240]


def test_local_match_is_distinct_from_recommending_the_map() -> None:
    assert not circles(GROUP[:3]).tech.examples
    report = circles(GROUP)
    assert not report.tech.is_candidate
    assert report.tech.sections == 1
    (example,) = report.tech.examples
    assert (example.start_ms, example.end_ms, example.note_count) == (0, 670, 5)
    assert example.window.rhythm_control
    assert example.window.rhythm_changes == example.window.spacing_changes == 3
    assert not example.window.slider_control
    assert not report.slider_tech.examples
    assert report.identity_sha256 == circles(GROUP).identity_sha256
    assert report.identity_sha256 != circles(GROUP + [90]).identity_sha256


def test_overlapping_windows_count_heads_and_strain_once() -> None:
    assert not circles(GROUP * 2).tech.is_candidate
    result = circles(GROUP * 2 + [90]).tech
    assert result.is_candidate
    assert result.sections == 1
    assert result.longest_notes == 10
    assert result.coverage == 1
    assert result.difficulty_share == pytest.approx(1)
    assert result.examples[0].difficulty_share == pytest.approx(1)
    assert not circles(GROUP * 3, no_strain=True).tech.is_candidate


def test_breaks_split_sections_and_examples_do_not_limit_totals() -> None:
    result = circles((GROUP + [500]) * 3 + GROUP).tech
    assert result.is_candidate
    assert result.sections == 4
    assert result.longest_notes == 5
    assert len(result.examples) == 3
    assert result.coverage == 1
    assert sum(e.difficulty_share for e in result.examples) < result.difficulty_share < 1
    assert list(result.examples) == sorted(
        result.examples, key=lambda e: (-e.difficulty_share, e.start_ms)
    )
    sparse = circles((GROUP + [500]) * 2 + [150] * 100).tech
    assert sparse.sections == 2
    assert sparse.coverage < 0.15
    assert not sparse.is_candidate


@pytest.mark.parametrize(
    "intervals", [[100] * 12, [100, 200] * 6, [90, 0, 100, 240], [90, 451, 100, 240]]
)
def test_simple_rhythm_or_invalid_transition_does_not_pass(intervals: list[int]) -> None:
    assert not circles(intervals).tech.examples


def test_rhythm_alone_is_insufficient() -> None:
    assert not circles(GROUP * 3, regular_spacing=True).tech.examples


@pytest.fixture
def reference_dll() -> Path:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(dll)


def slider_series(*, varied: bool, far: bool) -> bytes:
    times = [1000 + i * 400 for i in range(10)]
    timing = "".join(
        f"{time},{-100 if varied and i % 2 else -50},4,0,0,100,0,0\n"
        for i, time in enumerate(times)
    )
    rows = []
    for i, time in enumerate(times):
        x = 340 if far and i % 2 else 48
        rows.append(f"{x},100,{time},2,0,L|{x + 100}:100,1,100\n")
    return (HEADER.replace("[HitObjects]", timing + "[HitObjects]") + "".join(rows)).encode()


def test_slider_speed_and_exits_with_native_geometry(
    reference_dll: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = slider_series(varied=True, far=True)
    path = tmp_path / "synthetic.osu"
    path.write_bytes(data)
    assert main(["inspect-tech", str(tmp_path), "--reference-dll", str(reference_dll)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["configuration"]["version"] == VERSION
    assert report["source_sha256"] == parse_osu(data).source_sha256
    assert report["tech"]["is_candidate"] and report["slider_tech"]["is_candidate"]
    assert report["slider_tech"]["coverage"] == 1
    window = report["slider_tech"]["examples"][0]["window"]
    assert window["slider_tech"] and window["slider_speed_change"]
    assert window["sliders"] == 4 and window["fast_sliders"] == 2
    assert window["shaped_or_repeated_sliders"] == 0 and window["fast_exits"] > 0
    assert window["rhythm_changes"] == 0
    regular = slider_series(varied=False, far=True)
    control = inspect_tech(regular, parse_osu(regular), reference_dll)
    assert not control.tech.examples and not control.slider_tech.examples
    stationary = slider_series(varied=True, far=False)
    control = inspect_tech(stationary, parse_osu(stationary), reference_dll)
    assert not control.tech.examples and not control.slider_tech.examples


def test_repeated_sliders_with_rhythm_changes_and_constant_speed(reference_dll: Path) -> None:
    raw = (
        HEADER.replace("[HitObjects]", "0,-33,4,0,0,100,0,0\n[HitObjects]")
        + "".join(
            f"48,100,{1000 + i // 2 * 660 + i % 2 * 260},2,0,L|148:100,2,100\n" for i in range(10)
        )
    ).encode()
    report = inspect_tech(raw, parse_osu(raw), reference_dll)
    assert report.tech.is_candidate and report.slider_tech.is_candidate
    window = report.slider_tech.examples[0].window
    assert window.shaped_or_repeated_sliders == 4
    assert window.rhythm_changes == 3 and not window.slider_speed_change


def test_regular_patterns_are_not_tech(reference_dll: Path) -> None:
    for name, raw, _ in controls():
        report = inspect_tech(raw, parse_osu(raw), reference_dll)
        assert not report.tech.examples and not report.slider_tech.examples, name


def test_spinner_breaks_the_window(reference_dll: Path) -> None:
    raw = (
        HEADER
        + "40,100,0,1,0\n300,100,90,1,0\n256,192,330,8,0,370\n"
        + "70,100,430,1,0\n40,100,670,1,0\n300,100,760,1,0\n"
    ).encode()
    report = inspect_tech(raw, parse_osu(raw), reference_dll)
    assert not report.tech.examples and not report.slider_tech.examples
