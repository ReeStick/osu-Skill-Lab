import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from osu_skill_lab.analysis.gameplay import (
    EngineMovement,
    GameplayObject,
    GameplayReport,
    measure_gameplay,
)
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.cli import main
from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay

from .test_difficulty import HEADER, fixture


def circle_input(
    points: list[tuple[int, int, int]], *, beat_length: int = 500
) -> tuple[bytes, tuple[GameplayObject, ...], tuple[EngineMovement, ...]]:
    data = (
        HEADER.replace("0,500,4", f"0,{beat_length},4")
        + "\n".join(f"{x},{y},{time},1,0" for x, y, time in points)
        + "\n"
    ).encode()
    objects = tuple(
        GameplayObject("circle", time, x, y, 32, time, x, y, None) for x, y, time in points
    )
    engines = tuple(
        EngineMovement(
            target_index=i,
            delta_time_ms=delta,
            adjusted_delta_time_ms=max(25, delta),
            lazy_jump_distance_r50=0,
            minimum_jump_distance_r50=0,
            minimum_jump_time_ms=max(25, delta),
            angle_rad=None,
            lazy_travel_distance_r50=None,
            lazy_travel_time_ms=None,
            travel_distance_r50=None,
            travel_time_ms=None,
        )
        for i, delta in ((i, points[i][2] - points[i - 1][2]) for i in range(1, len(points)))
    )
    return data, objects, engines


def synthetic(
    data: bytes, objects: tuple[GameplayObject, ...], engines: tuple[EngineMovement, ...]
) -> GameplayReport:
    return measure_gameplay(
        parse_osu(data),
        objects,
        engines,
        upstream_revision="synthetic",
        package_version="synthetic",
    )


def test_relative_rhythm_direction_and_spacing_are_local() -> None:
    points = [(40, 40, 0), (72, 40, 100), (72, 104, 250), (104, 104, 550), (136, 104, 700)]
    report = synthetic(*circle_input(points))
    expected_ratios = [None, 1.5, 2, 0.5]
    assert [t.interval_ratio_to_previous for t in report.transitions] == expected_ratios
    assert [t.signed_circle_turn_deg for t in report.transitions] == [None, 90, -90, 0]
    assert [t.circle_spacing_ratio_to_previous for t in report.transitions] == [None, 2, 0.5, 1]
    assert report.summary.onset_interval_ratios.count == 3
    assert report.summary.onset_interval_ratios.p10 == pytest.approx(0.7)
    assert report.summary.onset_interval_ratios.p90 == pytest.approx(1.9)
    for bpm in (250, 1000):
        assert synthetic(*circle_input(points, beat_length=bpm)).transitions == report.transitions
    mirrored = synthetic(*circle_input([(512 - x, y, time) for x, y, time in points]))
    assert [t.signed_circle_turn_deg for t in mirrored.transitions] == [None, -90, 90, 0]


def test_concurrent_and_stationary_targets_do_not_produce_spurious_turns() -> None:
    report = synthetic(
        *circle_input([(40, 40, 0), (72, 40, 0), (72, 40, 100), (104, 40, 200), (72, 40, 300)])
    )
    assert [t.interval_ratio_to_previous for t in report.transitions] == [None, None, 1, 1]
    assert [t.signed_circle_turn_deg for t in report.transitions] == [None, None, None, 180]
    assert report.transitions[0].tail_velocity_radii_per_second is None
    assert report.transitions[1].head_spacing_radii == 0
    assert report.summary.nonpositive_onset_intervals == 1
    assert report.summary.absolute_circle_turn_deg.count == 1


def test_reference_alignment_and_nonfinite_data_are_rejected() -> None:
    data, objects, engines = circle_input([(40, 40, 0), (72, 40, 100)])
    for bad in (
        replace(engines[0], target_index=2),
        replace(engines[0], delta_time_ms=90),
        replace(engines[0], lazy_jump_distance_r50=float("nan")),
        replace(engines[0], lazy_travel_distance_r50=1),
    ):
        with pytest.raises(ValueError):
            synthetic(data, objects, (bad,))
    with pytest.raises(ValueError, match="count"):
        synthetic(data, objects, ())
    with pytest.raises(ValueError, match="duration"):
        synthetic(data, (objects[0], replace(objects[1], end_time_ms=200)), engines)


@pytest.fixture
def reference_dll() -> Path:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(dll)


def test_official_slider_repeat_and_sv(reference_dll: Path) -> None:
    header = HEADER.replace("[HitObjects]", "0,-50,4,0,0,100,0,0\n[HitObjects]")
    data = (
        header + "100,100,500,1,0\n100,100,1000,2,0,L|240:100,2,140\n350,100,1600,1,0\n"
    ).encode()
    report = inspect_gameplay(data, parse_osu(data), reference_dll)
    (slider,) = report.sliders
    assert slider.span_count == 2 and slider.span_duration_ms == pytest.approx(250)
    assert slider.end_ms == pytest.approx(1500)
    assert slider.traversal_length_radii == pytest.approx(2 * slider.path_length_radii)
    assert slider.traversal_velocity_radii_per_second == pytest.approx(
        slider.traversal_length_radii * 2
    )
    # An even number of spans ends at its head position, unlike one span.
    assert report.transitions[1].tail_spacing_radii == report.transitions[1].head_spacing_radii
    assert report.transitions[1].tail_gap_ms == pytest.approx(100)
    assert slider.lazy_travel_distance_r50 is not None and slider.lazy_travel_distance_r50 > 0
    assert slider.engine_travel_distance_r50 is not None
    assert slider.engine_travel_distance_r50 > slider.lazy_travel_distance_r50
    single = data.replace(b"L|240:100,2,140", b"L|240:100,1,140")
    single_report = inspect_gameplay(single, parse_osu(single), reference_dll)
    assert single_report.sliders[0].end_ms == pytest.approx(1250)
    assert single_report.sliders[0].path_length_radii == slider.path_length_radii
    leaving = single_report.transitions[1]
    assert leaving.tail_spacing_radii is not None and leaving.head_spacing_radii is not None
    assert leaving.tail_spacing_radii < leaving.head_spacing_radii
    assert leaving.tail_gap_ms == pytest.approx(350)
    assert leaving.engine.minimum_jump_time_ms is not None
    assert leaving.engine.minimum_jump_time_ms < leaving.onset_interval_ms
    slower = single.replace(b"0,-50,4", b"0,-100,4")
    slower_report = inspect_gameplay(slower, parse_osu(slower), reference_dll)
    assert slower_report.sliders[0].span_duration_ms == pytest.approx(500)
    assert slower_report.sliders[0].traversal_length_radii == slider.path_length_radii
    overlap = slower.replace(b"350,100,1600", b"350,100,1300")
    overlap_report = inspect_gameplay(overlap, parse_osu(overlap), reference_dll)
    assert overlap_report.transitions[1].tail_gap_ms == pytest.approx(-200)
    assert overlap_report.transitions[1].tail_velocity_radii_per_second is None
    assert overlap_report.summary.overlapping_target_intervals == 1


def test_official_first_slider_and_spinner_coverage(reference_dll: Path) -> None:
    data = fixture("slider_transition")
    report = inspect_gameplay(data, parse_osu(data), reference_dll)
    assert report.sliders[0].lazy_travel_distance_r50 is None
    assert report.summary.engine_lazy_slider_travel_distance_r50.count == 0
    assert report.transitions[0].tail_gap_ms == 100
    assert report.transitions[0].engine.minimum_jump_time_ms == 600
    data = (
        HEADER + "100,100,0,1,0\n200,100,100,1,0\n256,192,200,8,0,1000\n"
        "200,200,1100,1,0\n300,200,1200,1,0\n400,200,1300,1,0\n"
    ).encode()
    report = inspect_gameplay(data, parse_osu(data), reference_dll)
    assert report.summary.total_spinners == 1
    assert report.summary.spinner_adjacent_transitions == 2
    assert report.summary.circle_circle_transitions == 3
    assert [t.interval_ratio_to_previous for t in report.transitions] == [None, None, None, None, 1]
    for t in report.transitions[1:3]:
        assert t.head_spacing_radii is None and t.engine.lazy_jump_distance_r50 is None
    assert report.summary.total_transitions == 5


def test_gameplay_cli_summary_and_empty_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], reference_dll: Path
) -> None:
    data = fixture("empty")
    report = inspect_gameplay(data, parse_osu(data), reference_dll)
    assert report.summary.total_objects == 0 and not report.transitions and not report.sliders
    source = tmp_path / "example.osu"
    source.write_bytes(fixture("slider_transition"))
    args = ["inspect-gameplay", str(source), "--reference-dll", str(reference_dll)]
    assert main(args) == 0
    full = json.loads(capsys.readouterr().out)
    assert full["algorithm_version"] == "gameplay-transitions/2"
    assert len(full["transitions"]) == 3
    assert main([*args, "--summary-only"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["summary"] == full["summary"]
    assert "transitions" not in summary and "sliders" not in summary
