import json
from dataclasses import asdict
from itertools import accumulate

import pytest

from osu_skill_lab.analysis.features import extract_basic_features
from osu_skill_lab.analysis.patterns import SeriesQuery, inspect_intervals, inspect_patterns

from .test_features import beatmap


@pytest.mark.parametrize("interval", [75, 150])
def test_red_bpm_changes_grid_filter_but_preserves_real_intervals(interval: int) -> None:
    circles = "\n".join(f"{100 + 300 * (i % 2)},100,{i * interval},1,0" for i in range(16))
    fast = beatmap(circles, "0,300,4,0,0,100,1,0")
    slow = beatmap(circles, "0,600,4,0,0,100,1,0")
    changed = beatmap(circles, "200,600,4,0,0,100,1,0\n700,300,4,0,0,100,1,0")
    assert inspect_patterns(fast).series_count == int(interval == 75)
    assert inspect_patterns(slow).series_count == int(interval == 150)
    runs = inspect_intervals(fast).runs
    assert runs == inspect_intervals(slow).runs == inspect_intervals(changed).runs
    assert len(runs) == 1
    assert runs[0].mean_interval_ms == interval
    assert runs[0].median_raw_spacing_px == 300
    assert runs[0].note_count == 16


def test_spacing_changes_independently_of_timing_and_preserves_a_single_peak() -> None:
    def measure(xs: list[int]) -> tuple[float, float, float]:
        objects = "\n".join(f"{x},100,{i * 150},1,0" for i, x in enumerate(xs))
        (run,) = inspect_intervals(beatmap(objects)).runs
        return run.mean_interval_ms, run.median_raw_spacing_px, run.max_raw_spacing_px

    assert measure([10, 20, 30, 40, 50]) == (150, 10, 10)
    assert measure([10, 20, 30, 330, 340]) == (150, 10, 300)
    assert measure([10, 310, 10, 310, 10]) == (150, 300, 300)


def test_interval_changes_share_only_endpoint_and_ignore_single_gap() -> None:
    times = (0, 100, 205, 405, 605, 1205, 1305, 1405)
    parsed = beatmap("\n".join(f"10,20,{time},1,0" for time in times))
    assert [(r.start_ms, r.end_ms) for r in inspect_intervals(parsed).runs] == [
        (0, 205),
        (205, 605),
        (1205, 1405),
    ]


@pytest.mark.parametrize("boundary", ["0,0,100,1,0", "0,0,150,8,0,180", "0,0,150,2,0,L|10:0,1,10"])
def test_interval_run_stops_at_nonpositive_interval_or_non_circle(boundary: str) -> None:
    parsed = beatmap(f"0,0,0,1,0\n0,0,100,1,0\n{boundary}\n0,0,200,1,0")
    assert inspect_intervals(parsed).runs == ()


def test_series_preserve_order_lost_by_basic_features() -> None:
    def example(intervals: list[int]) -> str:
        return "\n".join(
            f"{100 + i * 10},100,{time},1,0"
            for i, time in enumerate(accumulate(intervals, initial=0))
        )

    timing = "0,320,4,0,0,100,1,0"
    long = beatmap(example([80] * 16 + [320] * 3), timing)
    short = beatmap(example(([80] * 4 + [320]) * 3 + [80] * 4), timing)
    assert extract_basic_features(long) == extract_basic_features(short)
    assert inspect_patterns(long).longest_series_notes == 17
    assert [span.note_count for span in inspect_patterns(short).matches] == [5, 5, 5, 5]
    assert len(inspect_patterns(long, SeriesQuery(min_notes=16)).matches) == 1
    assert not inspect_patterns(short, SeriesQuery(min_notes=16)).matches
    assert [r.note_count for r in inspect_intervals(long).runs] == [17, 4]
    assert [r.note_count for r in inspect_intervals(short).runs] == [5, 5, 5, 5]


def test_query_requires_all_conditions_in_same_series() -> None:
    objects = "\n".join(
        [f"{i * 10},100,{i * 125},1,0" for i in range(8)]
        + [f"{i * 100},100,{2000 + i * 125},1,0" for i in range(3)]
    )
    parsed = beatmap(objects)
    report = inspect_patterns(parsed)
    assert report.series_count == 2
    assert report.matches[0].median_raw_spacing_px == 10
    assert report.matches[1].median_raw_spacing_px == 100
    assert not inspect_patterns(parsed, SeriesQuery(min_notes=8, min_spacing_px=50)).matches
    assert inspect_patterns(parsed, SeriesQuery(min_notes=8, max_spacing_px=20)).matches == (
        report.matches[0],
    )
    assert not inspect_patterns(parsed, SeriesQuery(min_bpm=121)).matches
    assert not inspect_patterns(parsed, SeriesQuery(max_bpm=119)).matches


def test_timing_boundaries_noncircles_and_duplicate_timestamps_break_runs() -> None:
    parsed = beatmap(
        "0,0,-125,1,0\n"
        "0,0,0,1,0\n10,0,125,1,0\n20,0,250,1,0\n"
        "30,0,375,1,0\n40,0,475,1,0\n50,0,575,1,0\n"
        "60,0,675,2,0,L|70:0,1,10\n"
        "70,0,775,1,0\n80,0,875,1,0\n90,0,875,1,0\n"
        "100,0,975,1,0\n110,0,1075,1,0\n"
        "120,0,1175,8,0,1200\n",
        "0,500,4,0,0,100,1,0\n125,-50,4,0,0,100,0,0\n375,400,4,0,0,100,1,0",
    )
    result = inspect_patterns(parsed)
    assert result.circles_before_first_red_point == 1
    assert [(span.start_ms, span.end_ms, span.red_bpm) for span in result.matches] == [
        (0, 250, 120),
        (375, 575, 150),
        (875, 1075, 150),
    ]


def test_no_series_and_extreme_timing_serialize_as_finite_json() -> None:
    parsed = beatmap("0,0,0,1,0\n1,0,1,1,0\n2,0,2,1,0", "0,1e-300,4,0,0,100,1,0")
    result = inspect_patterns(parsed)
    assert result.longest_series_notes is None
    assert not result.matches
    assert json.dumps(asdict(result), allow_nan=False)


@pytest.mark.parametrize(
    "query",
    [
        {"min_notes": 2},
        {"min_bpm": float("nan")},
        {"max_bpm": float("inf")},
        {"min_spacing_px": -1},
        {"min_bpm": 200, "max_bpm": 100},
    ],
)
def test_invalid_query(query: dict[str, int | float]) -> None:
    with pytest.raises(ValueError):
        SeriesQuery(**query)  # type: ignore[arg-type]
