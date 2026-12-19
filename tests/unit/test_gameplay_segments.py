import json
import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.gameplay import EngineMovement, GameplayObject
from osu_skill_lab.analysis.gameplay_segments import (
    SegmentQuery,
    SegmentReport,
    measure_segments,
)
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.cli import main
from osu_skill_lab.infrastructure.reference_geometry import inspect_segments, inspect_visual

from .test_difficulty import HEADER, fixture
from .test_gameplay import circle_input


def measure(
    data: bytes,
    objects: tuple[GameplayObject, ...],
    engines: tuple[EngineMovement, ...],
    *,
    query: SegmentQuery,
) -> SegmentReport:
    return measure_segments(
        parse_osu(data),
        objects,
        engines,
        query,
        upstream_revision="synthetic",
        package_version="synthetic",
    )


def test_local_features_require_all_supporting_heads_inside_range() -> None:
    points = [(40, 40, 0), (72, 40, 100), (72, 104, 250), (104, 104, 550), (136, 104, 700)]
    (segment,) = measure(*circle_input(points), query=SegmentQuery(TimeRange(100, 551))).segments
    assert (segment.first_object_index, segment.last_object_index) == (1, 3)
    assert segment.summary.total_objects == 3
    assert segment.summary.total_transitions == 2
    assert segment.summary.positive_onset_intervals_ms.median == 225
    assert segment.summary.onset_interval_ratios.count == 1
    assert segment.summary.onset_interval_ratios.median == 2
    assert segment.summary.absolute_circle_turn_deg.count == 1
    assert segment.summary.absolute_circle_turn_deg.median == 90
    assert segment.summary.circle_spacing_ratios.median == 0.5
    assert segment.head_distance_sum_radii == 3
    assert segment.tail_distance_sum_radii == 3
    assert segment.intervals_relative_to_median.minimum == pytest.approx(2 / 3)
    assert segment.intervals_relative_to_median.maximum == pytest.approx(4 / 3)
    assert segment.object_free_gaps_ms.count == 3
    assert segment.object_free_gaps_ms.maximum == 300


def test_timeline_half_open_ranges_include_final_head_and_empty_windows() -> None:
    data = circle_input([(40, 40, 1000), (72, 40, 1250), (104, 40, 1750)])
    report = measure(*data, query=SegmentQuery(window_ms=250))
    assert report.analyzed_range == TimeRange(1000, 1751)
    assert [s.summary.total_objects for s in report.segments] == [1, 1, 0, 1]
    assert [s.time_range.duration_ms for s in report.segments] == [250, 250, 250, 1]
    assert [s.partial_window for s in report.segments] == [False, False, False, True]
    assert report.segments[2].object_free_gaps_ms.maximum == 250
    assert report.segments[2].first_object_index is None
    overlapping = measure(
        *data, query=SegmentQuery(TimeRange(1000, 1800), window_ms=500, step_ms=250)
    )
    assert [s.summary.total_objects for s in overlapping.segments] == [2, 1, 1, 1]
    assert overlapping.segments[0].target_onsets_per_second == 4
    assert overlapping.segments[0].summary.total_transitions == 1


def test_empty_map_and_explicit_empty_selection() -> None:
    empty = circle_input([])
    assert measure(*empty, query=SegmentQuery()).segments == ()
    (segment,) = measure(*empty, query=SegmentQuery(TimeRange(-100, 100))).segments
    assert segment.summary.total_objects == 0
    assert segment.summary.positive_onset_intervals_ms.median is None
    assert segment.object_free_gaps_ms.maximum == 200
    assert segment.target_onsets_per_second == 0


def test_bad_windows_and_output_bound() -> None:
    with pytest.raises(ValueError):
        TimeRange(100, 100)
    with pytest.raises(ValueError):
        SegmentQuery(window_ms=float("nan"))
    with pytest.raises(ValueError):
        SegmentQuery(step_ms=500)
    with pytest.raises(ValueError, match="Too many windows"):
        measure(*circle_input([]), query=SegmentQuery(TimeRange(0, 10001), window_ms=1))


@pytest.fixture
def reference_dll() -> Path:
    value = os.getenv("OSU_REFERENCE_DLL")
    if not value:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(value)


def test_overlapping_slider_occupancy_and_incomplete_tail(reference_dll: Path) -> None:
    data = (
        HEADER + "100,100,500,1,0\n100,100,1000,2,0,L|240:100,1,140\n"
        "350,100,1300,1,0\n256,192,1400,8,0,1800\n300,100,1900,1,0\n"
    ).encode()

    def select(start: float, end: float) -> SegmentReport:
        return inspect_segments(
            data, parse_osu(data), reference_dll, SegmentQuery(TimeRange(start, end))
        )

    (partial,) = select(1000, 1400).segments
    assert partial.summary.total_sliders == 1
    assert partial.complete_sliders == 0
    assert partial.summary.head_spacing_radii.count == 1
    assert partial.summary.tail_spacing_radii.count == 0
    assert partial.summary.tail_gap_ms.count == 0
    assert partial.summary.engine_minimum_jump_time_ms.count == 0
    assert partial.summary.overlapping_target_intervals == 1
    assert partial.slider_occupied_ms == partial.occupied_ms == 400
    assert partial.object_free_gaps_ms.count == 0

    (carry,) = select(1100, 1200).segments
    assert carry.summary.total_objects == 0
    assert carry.slider_occupied_ms == carry.occupied_ms == 100

    (union,) = select(1200, 1600).segments
    assert union.slider_occupied_ms == 300
    assert union.spinner_occupied_ms == 200
    assert union.occupied_ms == 400
    assert union.object_free_gaps_ms.count == 0
    (complete,) = select(1000, 1500).segments
    assert complete.complete_sliders == 1
    assert complete.summary.tail_spacing_radii.count == 1
    assert complete.complete_slider_distance_sum_radii > 0


def test_segments_cli_single_range(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], reference_dll: Path
) -> None:
    path = tmp_path / "example.osu"
    path.write_bytes(fixture("slider_transition"))
    assert (
        main(
            [
                "inspect-segments",
                str(path),
                "--reference-dll",
                str(reference_dll),
                "--range-ms",
                "1500",
                "1800",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["algorithm_version"] == "gameplay-segments/2"
    assert report["segments"][0]["summary"]["total_objects"] == 2
    assert report["segments"][0]["summary"]["onset_interval_ratios"]["count"] == 0


def test_combined_segment_visual_context_uses_same_anchors(reference_dll: Path) -> None:
    data = fixture("series")
    beatmap = parse_osu(data)
    query = SegmentQuery(TimeRange(1000, 1500), window_ms=250)
    report = inspect_segments(data, beatmap, reference_dll, query, include_visual=True)
    assert report.visual_algorithm_version == "visual-head-context/2"
    assert report.visual_pair_checks is not None
    for segment in report.segments:
        assert segment.visual_summary is not None
        assert segment.visual_summary.anchors == segment.summary.total_objects == 2
        # Future heads beyond the window remain visible to these anchors.
        assert segment.visual_summary.visible_other_heads.maximum == 4
        assert (
            segment.visual_summary
            == inspect_visual(data, beatmap, reference_dll, segment.time_range).summary
        )
