import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from osu_skill_lab.analysis import visual_context
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.analysis.visual_context import VisualObject, VisualReport, measure_visual_context
from osu_skill_lab.cli import main
from osu_skill_lab.infrastructure.reference_geometry import inspect_visual

from .test_difficulty import HEADER, fixture
from .test_gameplay import circle_input


def visual_input(
    points: list[tuple[int, int, int]],
) -> tuple[bytes, tuple[VisualObject, ...]]:
    data, objects, _ = circle_input(points)
    return data, tuple(
        VisualObject(o.kind, o.time_ms, o.x, o.y, o.radius, 1000, 400, 0) for o in objects
    )


def measure(
    data: bytes, objects: tuple[VisualObject, ...], bounds: TimeRange | None = None
) -> VisualReport:
    return measure_visual_context(
        parse_osu(data), objects, bounds, upstream_revision="synthetic", package_version="synthetic"
    )


def test_visibility_includes_visible_future_heads_outside_anchor_range() -> None:
    points = [
        (40, 40, -100),
        (40, 40, 0),
        (40, 40, 100),
        (72, 40, 800),
        (104, 40, 900),
        (40, 40, 1000),
    ]
    data, objects = visual_input(points)
    report = measure(data, objects, TimeRange(0, 1))
    (head,) = report.heads
    assert head.visible_other_heads == 3
    assert head.fully_visible_other_heads == 1
    assert head.visible_opacity_sum == pytest.approx(1.75)
    assert head.overlapping_other_heads == 2  # 64 px is exactly touching.
    assert head.coincident_other_heads == 1
    assert head.overlapping_opacity_sum == pytest.approx(1.5)
    assert head.maximum_individual_overlap_fraction == 1
    assert head.nearest_visible_spacing_radii == 0
    assert head.nearest_overlapping_onset_delta_ms == 100
    assert head == measure(data, objects).heads[1]


def test_overlap_area_and_simultaneous_heads() -> None:
    report = measure(*visual_input([(40, 40, 100), (72, 40, 100)]))
    assert len(report.heads) == 2
    for head in report.heads:
        assert head.visible_other_heads == head.simultaneous_other_heads == 1
        assert head.overlapping_other_heads == 1
        assert head.maximum_individual_overlap_fraction == pytest.approx(0.3910022189)
        assert head.nearest_overlapping_onset_delta_ms == 0
        assert head.coincident_other_heads == 0


def test_empty_visibility_and_invalid_reference_values() -> None:
    report = measure(*visual_input([]))
    assert report.summary.anchors == 0
    assert report.summary.visible_other_heads.median is None
    data, objects = visual_input([(40, 40, 0)])
    (head,) = measure(data, objects).heads
    assert head.visible_other_heads == head.overlapping_other_heads == 0
    assert head.nearest_visible_spacing_radii is None
    assert head.maximum_individual_overlap_fraction == 0
    with pytest.raises(ValueError, match="visibility times"):
        measure(data, (replace(objects[0], preempt_ms=0),))


def test_visual_pair_budget_reports_incomplete_request(monkeypatch: pytest.MonkeyPatch) -> None:
    data, objects = visual_input([(40, 40, 0), (72, 40, 100), (104, 40, 200)])
    monkeypatch.setattr(visual_context, "MAX_PAIR_CHECKS", 1)
    with pytest.raises(ValueError, match="Visual pair budget exceeded"):
        measure(data, objects)
    assert measure(data, objects, TimeRange(100, 101)).summary.anchors == 1


@pytest.fixture
def reference_dll() -> Path:
    value = os.getenv("OSU_REFERENCE_DLL")
    if not value:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(value)


def test_official_approach_time_and_actual_stacking(reference_dll: Path) -> None:
    data = fixture("series")
    fast = inspect_visual(data, parse_osu(data), reference_dll, None)
    data = data.replace(b"ApproachRate:9", b"ApproachRate:5")
    slow = inspect_visual(data, parse_osu(data), reference_dll, None)
    assert fast.heads[0].preempt_ms == pytest.approx(600)
    assert slow.heads[0].preempt_ms == pytest.approx(1200)
    assert slow.heads[0].visible_other_heads > fast.heads[0].visible_other_heads
    data = (HEADER + "100,100,1000,1,0\n100,100,1100,1,0\n300,100,1500,1,0\n").encode()
    stacked = inspect_visual(data, parse_osu(data), reference_dll, None)
    data = data.replace(b"StackLeniency:0.7", b"StackLeniency:0")
    exact = inspect_visual(data, parse_osu(data), reference_dll, None)
    assert stacked.summary.stacked_heads > 0
    assert exact.summary.stacked_heads == 0
    assert exact.heads[0].coincident_other_heads == 1
    assert exact.heads[0].maximum_individual_overlap_fraction == 1
    assert stacked.heads[0].maximum_individual_overlap_fraction < 1


def test_visual_cli_spinners_and_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], reference_dll: Path
) -> None:
    data = (HEADER + "100,100,1000,1,0\n256,192,1100,8,0,1800\n100,100,1850,1,0\n").encode()
    path = tmp_path / "example.osu"
    path.write_bytes(data)
    args = ["inspect-visual", str(path), "--reference-dll", str(reference_dll)]
    assert main(args) == 0
    full = json.loads(capsys.readouterr().out)
    assert full["algorithm_version"] == "visual-head-context/1"
    assert full["total_map_objects"] == 3 and full["total_map_heads"] == 2
    assert full["heads"][0]["visible_other_heads"] == 0
    assert main([*args, "--summary-only"]) == 0
    short = json.loads(capsys.readouterr().out)
    assert short["summary"] == full["summary"]
    assert "heads" not in short
