import json
import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.circle_windows import WindowReport, measure_circle_windows
from osu_skill_lab.analysis.geometry import EffectiveObject
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.cli import main

from .test_difficulty import HEADER


def circles(
    xs: list[int], interval: int = 100, beat_length: int = 500, break_at: int | None = None
) -> tuple[bytes, tuple[EffectiveObject, ...]]:
    objects = []
    effective = []
    for i, x in enumerate(xs):
        time = 1000 + interval * i
        if i == break_at:
            objects.append(f"{x},100,{time},2,0,L|320:160,1,80")
            effective.append(EffectiveObject("slider", time, x, 100, 16))
        else:
            objects.append(f"{x},100,{time},1,0")
            effective.append(EffectiveObject("circle", time, x, 100, 16))
    data = HEADER.replace("0,500,4", f"0,{beat_length},4") + "\n".join(objects) + "\n"
    return data.encode(), tuple(effective)


def measure(data: bytes, effective: tuple[EffectiveObject, ...]) -> WindowReport:
    return measure_circle_windows(
        parse_osu(data), effective, upstream_revision="synthetic", package_version="synthetic"
    )


def test_equal_cadence_jump_spaced_and_dense_shapes() -> None:
    jump = measure(*circles([40, 260] * 6))
    spaced = measure(*circles([40 + 36 * i for i in range(12)]))
    dense = measure(*circles([40 + 12 * i for i in range(12)]))
    assert [s.candidate for s in jump.spans] == ["jump"]
    assert {s.candidate for s in spaced.spans} == {"spaced_stream", "stream"}
    assert [s.candidate for s in dense.spans] == ["stream"]
    for item in (jump, spaced, dense):
        assert item.examined_circle_transitions == item.eligible_circle_transitions == 11
        for span in item.spans:
            assert span.supporting_windows == item.examined_windows == 8
            assert (span.note_count, span.start_ms, span.end_ms) == (12, 1000, 2100)
            assert span.shape.transitions_per_second == 10
    assert jump.spans[0].shape.median_turn_deg == 180
    assert spaced.spans[0].shape.median_turn_deg == 0


def test_spacing_alone_and_stationary_centres_are_insufficient() -> None:
    # Identical spacing and cadence to a spaced straight line, but repeated reversals.
    assert not measure(*circles([40, 76] * 6)).spans
    assert not measure(*circles([100] * 12)).spans
    assert not measure(*circles([100, 280, 280, 100, 280])).spans
    assert not measure(*circles([40, 60, 80, 100, 300])).spans


def test_stream_length_and_break_boundaries() -> None:
    x = list(range(20, 400, 20))
    assert not measure(*circles(x[:9])).spans
    assert measure(*circles(x[:10])).spans[0].note_count == 10
    broken = measure(*circles(x, break_at=9))
    assert not broken.spans and broken.examined_circle_transitions == 16
    short = measure(*circles(x[:4]))
    assert short.eligible_circle_transitions == 3 and short.examined_circle_transitions == 0


def test_local_spaced_section_survives_dense_run_median() -> None:
    # Enough dense transitions to hide a wide subsection under a whole-run median.
    xs = [i * 3 for i in range(25)] + [72 + 33 * i for i in range(1, 13)]
    spans = measure(*circles(xs)).spans
    stream, spaced = spans
    assert stream.candidate == "stream" and stream.shape.median_spacing_radii < 2
    assert spaced.candidate == "spaced_stream"
    assert stream.start_ms < spaced.start_ms < spaced.end_ms == stream.end_ms
    assert spaced.shape.median_spacing_radii >= 2


def test_same_fast_run_can_change_from_stream_to_jumps() -> None:
    xs = [20 + i * 10 for i in range(12)] + [340, 140] * 6
    result = measure(*circles(xs, interval=115))
    stream, jump = result.spans
    assert stream.candidate == "stream" and jump.candidate == "jump"
    assert stream.end_ms < jump.end_ms and stream.start_ms < jump.start_ms
    assert stream.shape.transitions_per_second == pytest.approx(jump.shape.transitions_per_second)
    assert not any(s.candidate == "spaced_stream" for s in result.spans)


@pytest.mark.parametrize("beat_length", [250, 500, 1000])
def test_red_timing_is_irrelevant_but_real_speed_matters(beat_length: int) -> None:
    xs = list(range(20, 420, 36))
    assert measure(*circles(xs, beat_length=beat_length)).spans == measure(*circles(xs)).spans
    assert not measure(*circles(xs, interval=160, beat_length=beat_length)).spans


def test_window_cli_with_official_geometry(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    data, _ = circles([40, 390] * 6)
    source = tmp_path / "jumps.osu"
    source.write_bytes(data)
    assert main(["inspect-circle-windows", str(source), "--reference-dll", dll]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["source_sha256"] == parse_osu(data).source_sha256
    assert report["geometry_package_version"] == "2025.1013.0"
    assert report["spans"][0]["candidate"] == "jump"
    assert (
        main(["inspect-circle-windows", str(source), "--reference-dll", str(tmp_path / "missing")])
        == 1
    )
    assert "reference_geometry_unavailable" in capsys.readouterr().err
