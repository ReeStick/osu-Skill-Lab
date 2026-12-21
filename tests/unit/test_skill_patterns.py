import os
from dataclasses import replace
from itertools import accumulate
from pathlib import Path

import pytest

from osu_skill_lab.analysis.map_skills import (
    KINDS,
    SKILLS,
    SkillCoverage,
    SkillDefinition,
    main_skills,
    summarize,
)
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.skill_patterns import catalogue_patterns, measure_skill_patterns
from osu_skill_lab.application.segment_preparation import prepare_segments
from tests.unit.test_difficulty import HEADER
from tests.unit.test_gameplay import circle_input, synthetic


def test_collinear_reversals_and_forward_motion_at_threshold() -> None:
    for xs in ([45, 250, 455], [45, 250, 45]):
        for interval in (160, 200, 201):
            data, objects, engine = circle_input(
                [(x, 140, 1000 + i * interval) for i, x in enumerate(xs)]
            )
            out = measure_skill_patterns(parse_osu(data), synthetic(data, objects, engine))
            assert [s.candidate for s in out.spans] == ["linear_jump"]
    data, objects, engine = circle_input([(45, 45, 1000), (250, 45, 1200), (250, 250, 1400)])
    assert not measure_skill_patterns(parse_osu(data), synthetic(data, objects, engine)).spans


def test_spacing_change_and_no_burst_inside_long_regular_tapping() -> None:
    xs = [20, 39, 58, 77, 96, 115, 192, 269, 346, 423, 500]
    data, objects, engine = circle_input([(x, 140, 1000 + i * 80) for i, x in enumerate(xs)])
    spans = measure_skill_patterns(parse_osu(data), synthetic(data, objects, engine)).spans
    assert {s.candidate for s in spans} >= {"stream", "cutstream"}
    assert not any("burst" in s.candidate for s in spans)


def test_slow_jump_and_minimum_five_notes() -> None:
    for n in (3, 4, 5, 6):
        data, objects, engine = circle_input(
            [(80 + 180 * (i % 2), 140, 1000 + i * 227) for i in range(n)]
        )
        report = catalogue_patterns(parse_osu(data), synthetic(data, objects, engine))
        if n < 5:
            assert not report.spans
        else:
            assert {"jump", "linear_jump"} <= {p.candidate for p in report.spans}
            assert all(p.note_count >= 5 for p in report.spans)


def test_whole_map_note_coverage_and_family_union() -> None:
    data, objects, engine = circle_input(
        [(80 + 300 * (i % 2), 140, 1000 + i * 160) for i in range(5)]
    )
    report = catalogue_patterns(parse_osu(data), synthetic(data, objects, engine))
    span = next(p for p in report.spans if p.candidate == "jump")
    for kind in KINDS:
        short = replace(span, candidate=kind, end_index=3, note_count=4)
        assert not summarize((short,), 100)
        local = replace(span, candidate=kind)
        assert next(s for s in summarize((local,), 100) if s.skill == kind).coverage == 0.05
        assert next(s for s in summarize((local,), 25) if s.skill == kind).coverage == 0.2
    linear = replace(span, candidate="linear_jump")
    shifted = replace(span, candidate="slider_jump", start_index=3, end_index=7)
    mixed = replace(span, candidate="stream")
    skills = {s.skill: s for s in summarize((span, linear, shifted, mixed), 25)}
    assert skills["jump"].covered_notes == 8
    assert skills["stream"].covered_notes == 5


def test_relative_cut_between_tight_notes() -> None:
    for xs, expected in (([40, 45, 50, 109, 114, 119], True), ([40, 45, 50, 55, 60, 65], False)):
        data, objects, engine = circle_input([(x, 140, 1000 + i * 87) for i, x in enumerate(xs)])
        report = catalogue_patterns(parse_osu(data), synthetic(data, objects, engine))
        cuts = [p for p in report.spans if p.candidate == "cutstream"]
        assert bool(cuts) == expected
        if expected:
            assert cuts[0].note_count == 6
            assert cuts[0].cut_target_ms == 1261


def test_spaced_stream_subsection_inherits_long_stream_context() -> None:
    xs = list(accumulate([18, *([15] * 4), *([85] * 4), *([15] * 5)]))
    data, objects, engine = circle_input([(x, 120, 1000 + i * 80) for i, x in enumerate(xs)])
    beatmap = parse_osu(data)
    report = synthetic(data, objects, engine)
    legacy = measure_skill_patterns(beatmap, report)
    assert not any(span.candidate == "spaced_stream" for span in legacy.spans)
    spans = catalogue_patterns(beatmap, report).spans
    assert {(s.start_index, s.end_index) for s in spans if s.candidate == "stream"} == {(0, 13)}
    assert {(s.start_index, s.end_index) for s in spans if s.candidate == "spaced_stream"} == {
        (3, 9)
    }
    assert not any("burst" in s.candidate for s in spans)
    assert next(s for s in summarize(spans, 14) if s.skill == "spaced_stream").covered_notes == 7


def test_spaced_burst_without_long_parent_stays_burst() -> None:
    data, objects, engine = circle_input([(30 + i * 85, 140, 1000 + i * 80) for i in range(5)])
    spans = catalogue_patterns(parse_osu(data), synthetic(data, objects, engine)).spans
    assert {s.candidate for s in spans} == {"burst", "spaced_burst"}
    assert all(s.note_count == 5 for s in spans)


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"jump": 6500, "stream": 2000, "burst": 1500}, {"jump"}),
        ({"jump": 3200, "stream": 2600, "burst": 1900}, {"jump", "stream"}),
        ({"jump": 3000, "stream": 2000, "burst": 1999}, {"jump", "stream"}),
        ({"jump": 900, "stream": 1500, "burst": 1200}, {"stream", "burst"}),
        ({"jump": 1200, "stream": 900}, {"jump"}),
        ({"jump": 999, "stream": 800}, set()),
        ({"jump": 1000}, {"jump"}),
        ({"jump": 2500, "stream": 2500, "burst": 2500}, {"jump", "stream", "burst"}),
        ({"jump": 5500, "linear_jump": 4000, "slider_jump": 1500}, {"jump", "linear_jump"}),
        ({"jump": 6000, "stream": 3000, "spaced_stream": 2500}, {"jump"}),
        (
            {"jump": 3000, "linear_jump": 1500, "slider_jump": 1000},
            {"jump", "linear_jump", "slider_jump"},
        ),
        ({}, set()),
    ],
)
def test_main_skill_selection(counts: dict[str, int], expected: set[str]) -> None:
    rows = [SkillCoverage(key, count, count / 10_000, 1, count) for key, count in counts.items()]
    assert main_skills(rows, 10_000) == expected


def test_ability_and_pattern_groups_have_independent_leaders() -> None:
    definitions = {
        **SKILLS,
        "stamina": SkillDefinition("ability"),
        "speed": SkillDefinition("ability"),
        "reading": SkillDefinition("ability"),
        "sustained_speed": SkillDefinition("ability", "speed"),
    }
    counts = {
        "stream": 4200,
        "burst": 1500,
        "stamina": 6500,
        "speed": 6200,
        "reading": 2200,
        "sustained_speed": 3000,
        "experimental": 9900,
    }
    rows = [SkillCoverage(key, count, count / 10_000, 1, count) for key, count in counts.items()]
    assert main_skills(rows, 10_000, definitions) == {
        "stream",
        "stamina",
        "speed",
        "sustained_speed",
    }
    assert not main_skills(rows, 4, definitions)


def test_tapping_group_ending_at_slider_head() -> None:
    if not os.getenv("OSU_REFERENCE_DLL"):
        pytest.skip("Set OSU_REFERENCE_DLL")
    data = (
        HEADER
        + "".join(f"{40 + 40 * i},140,{1000 + i * 87},1,0\n" for i in range(4))
        + "200,140,1348,2,0,L|320:140,1,120\n"
    ).encode()
    snapshot = prepare_segments(data, parse_osu(data), Path(os.environ["OSU_REFERENCE_DLL"]))
    assert snapshot.status == "complete"
    burst = next(s for s in summarize(snapshot.candidates, 5) if s.skill == "burst")
    assert burst.coverage == 1 and burst.longest_notes == 5
    assert next(s for s in snapshot.candidates if s.candidate == "burst").end_ms == 1348
