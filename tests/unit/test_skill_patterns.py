import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.skill_patterns import measure_skill_patterns
from osu_skill_lab.analysis.skill_ranking import summarize_skills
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
    burst = next(s for s in summarize_skills(snapshot) if s.skill == "burst")
    assert burst.coverage == 1 and burst.longest_transitions == 4
    assert snapshot.candidates[burst.evidence_ordinal].end_ms == 1348
