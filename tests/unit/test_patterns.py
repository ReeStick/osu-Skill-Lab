import json
from dataclasses import asdict
from itertools import accumulate

import pytest

from osu_skill_lab.analysis.features import extract_basic_features
from osu_skill_lab.analysis.patterns import SeriesQuery, inspect_patterns

from .test_features import beatmap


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
