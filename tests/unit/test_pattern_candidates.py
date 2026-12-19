import json
import os
from math import cos, radians, sin
from pathlib import Path

import pytest

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.pattern_candidates import PatternReport, measure_pattern_candidates
from osu_skill_lab.cli import main
from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay

from .test_difficulty import HEADER, fixture
from .test_gameplay import circle_input, synthetic


def measure(points: list[tuple[int, int, int]]) -> PatternReport:
    data, objects, engine = circle_input(points)
    return measure_pattern_candidates(parse_osu(data), synthetic(data, objects, engine))


def test_coherent_arc_and_alternating_turns_at_equal_cadence() -> None:
    def points(alternate: bool) -> list[tuple[int, int, int]]:
        x, y = 100.0, 100.0
        direction = 0.0
        result = [(round(x), round(y), 1000)]
        for i in range(1, 12):
            x += 80 * cos(radians(direction))
            y += 80 * sin(radians(direction))
            result.append((round(x), round(y), 1000 + i * 100))
            direction += -72 if alternate and i % 2 == 0 else 72
        return result

    coherent = measure(points(False))
    zigzag = measure(points(True))
    assert any(s.candidate == "spaced_stream" and s.note_count == 12 for s in coherent.spans)
    assert not any(s.candidate == "spaced_stream" for s in zigzag.spans)


def test_short_linear_jump_and_isolated_cut() -> None:
    linear = measure([(40, 100, 1000), (220, 100, 1100), (400, 100, 1200)])
    (span,) = linear.spans
    assert span.candidate == "linear_jump" and span.note_count == 3
    xs = [20 + i * 20 if i < 6 else 20 + i * 20 + 80 for i in range(12)]
    cut = measure([(x, 100, 1000 + i * 100) for i, x in enumerate(xs)])
    (span,) = [s for s in cut.spans if s.candidate == "cutstream"]
    assert span.cut_target_ms == 1600
    assert span.cut_spacing_ratio == 5


def test_relative_cadence_evidence_has_no_red_bpm_dependency() -> None:
    pts = (
        [(20, 100, 0), (40, 100, 200)]
        + [(60 + i * 20, 100, 300 + i * 100) for i in range(10)]
        + [(300, 100, 1400)]
    )
    result = measure(pts)
    stream = next(s for s in result.spans if s.candidate == "stream")
    assert stream.median_interval_ms == 100
    assert stream.nearby_interval_median_ms == 200
    assert stream.interval_ratio_to_nearby == 0.5
    assert stream.nearby_interval_count == 2


@pytest.fixture
def reference_dll() -> Path:
    value = os.getenv("OSU_REFERENCE_DLL")
    if not value:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(value)


def test_slider_exit_jump_and_head_spacing_counterexample(reference_dll: Path) -> None:
    data = (
        HEADER.replace("StackLeniency:0.7", "StackLeniency:0")
        + "100,100,1000,2,0,L|240:100,1,140\n440,100,1550,1,0\n"
    ).encode()
    parsed = parse_osu(data)
    result = measure_pattern_candidates(parsed, inspect_gameplay(data, parsed, reference_dll))
    (span,) = result.spans
    assert span.candidate == "slider_jump"
    assert span.median_tail_gap_ms == 50 and span.median_interval_ms == 550
    data = (
        HEADER.replace("StackLeniency:0.7", "StackLeniency:0")
        + "100,100,1000,2,0,L|380:100,1,280\n380,100,2050,1,0\n"
    ).encode()
    parsed = parse_osu(data)
    report = inspect_gameplay(data, parsed, reference_dll)
    assert report.transitions[0].head_spacing_radii is not None
    assert report.transitions[0].head_spacing_radii > 5
    assert not measure_pattern_candidates(parsed, report).spans


def test_pattern_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], reference_dll: Path
) -> None:
    path = tmp_path / "example.osu"
    path.write_bytes(fixture("jumps"))
    assert (
        main(["inspect-pattern-candidates", str(path), "--reference-dll", str(reference_dll)]) == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["algorithm_version"] == "gameplay-pattern-candidates/2"
    assert result["spans"][0]["candidate"] == "jump"
