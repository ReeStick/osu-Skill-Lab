import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.gameplay_segments import SegmentQuery
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.playback import PlaybackContext
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.infrastructure.reference_geometry import (
    inspect_gameplay,
    inspect_segments,
    inspect_visual,
)

from .test_difficulty import HEADER, fixture


@pytest.fixture
def reference_dll() -> Path:
    value = os.getenv("OSU_REFERENCE_DLL")
    if not value:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(value)


@pytest.mark.parametrize(
    "names,rate",
    [
        ("HR,EZ", None),
        ("DT,HT", None),
        ("FL", None),
        ("DT", 0.75),
        ("NM", float("inf")),
        ("NM", 1.234),
    ],
)
def test_invalid_playback_context(names: str, rate: float | None) -> None:
    with pytest.raises(ValueError):
        PlaybackContext.from_names(names, rate)


def test_rate_and_mods_from_official_geometry(reference_dll: Path) -> None:
    data = (
        HEADER.replace("StackLeniency:0.7", "StackLeniency:0")
        + "100,100,1000,1,0\n150,100,1100,1,0\n150,150,1200,1,0\n"
        "150,150,1400,2,0,L|290:150,1,140\n350,150,2000,1,0\n"
    ).encode()
    b = parse_osu(data)
    original = inspect_gameplay(data, b, reference_dll)
    fast = inspect_gameplay(data, b, reference_dll, PlaybackContext.from_names("DT", 1.35))
    slow = inspect_gameplay(data, b, reference_dll, PlaybackContext.from_names("HT"))
    assert fast.clock_rate == 1.35
    for a, f, s in zip(original.transitions, fast.transitions, slow.transitions, strict=True):
        assert (a.start_ms, a.end_ms) == (f.start_ms, f.end_ms) == (s.start_ms, s.end_ms)
        assert f.onset_interval_ms == pytest.approx(a.onset_interval_ms / 1.35)
        assert s.onset_interval_ms == pytest.approx(a.onset_interval_ms / 0.75)
        assert f.head_spacing_radii == a.head_spacing_radii
    assert fast.sliders[0].span_duration_ms == pytest.approx(
        original.sliders[0].span_duration_ms / 1.35
    )
    lazy_time = original.sliders[0].lazy_travel_time_ms
    assert lazy_time is not None
    assert fast.sliders[0].lazy_travel_time_ms == pytest.approx(lazy_time / 1.35)
    hr = inspect_gameplay(data, b, reference_dll, PlaybackContext.from_names("HR"))
    ez = inspect_gameplay(data, b, reference_dll, PlaybackContext.from_names("EZ"))
    turn = original.transitions[1].signed_circle_turn_deg
    assert turn is not None
    assert hr.transitions[1].signed_circle_turn_deg == -turn
    normal_spacing = original.transitions[1].head_spacing_radii
    hr_spacing = hr.transitions[1].head_spacing_radii
    ez_spacing = ez.transitions[1].head_spacing_radii
    assert normal_spacing is not None and hr_spacing is not None and ez_spacing is not None
    assert hr_spacing > normal_spacing > ez_spacing


def test_segments_rate_and_history(reference_dll: Path) -> None:
    data = fixture("series")
    b = parse_osu(data)
    query = SegmentQuery(TimeRange(1000, 2000), window_ms=500, load_half_life_ms=500)
    report = inspect_segments(
        data,
        b,
        reference_dll,
        query,
        include_visual=True,
        playback=PlaybackContext.from_names("DT"),
    )
    a, second = report.segments
    assert a.duration_gameplay_ms == pytest.approx(500 / 1.5)
    assert a.target_onsets_per_second == pytest.approx(12)
    assert a.load_before_start.onset_mass == 0
    assert a.load_before_end == second.load_before_start
    assert second.load_before_start.onset_mass > 0
    empty = inspect_segments(
        data,
        b,
        reference_dll,
        SegmentQuery(TimeRange(4000, 4750), load_half_life_ms=500),
        playback=PlaybackContext.from_names("DT"),
    ).segments[0]
    assert empty.summary.total_objects == 0
    assert empty.load_before_end.onset_mass == pytest.approx(empty.load_before_start.onset_mass / 2)


def test_visual_mods_and_slider_traces(reference_dll: Path) -> None:
    data = (
        HEADER + "100,100,1000,2,0,L|240:100,1,140\n170,100,1250,1,0\n"
        "240,100,1450,1,0\n300,100,1800,1,0\n"
    ).encode()
    b = parse_osu(data)
    report = inspect_visual(data, b, reference_dll, TimeRange(1250, 1251))
    (head,) = report.heads
    assert head.scheduled_other_slider_traces == head.active_other_slider_traces == 1
    assert head.overlapping_slider_traces == 1
    # Point is on the interior of the trace, a disk at the tail lies separately.
    assert head.nearest_slider_trace_spacing_radii == pytest.approx(0, abs=0.3)
    no_mod = inspect_visual(data, b, reference_dll, None)
    fast = inspect_visual(data, b, reference_dll, None, PlaybackContext.from_names("DT"))
    assert fast.heads[0].preempt_ms == pytest.approx(no_mod.heads[0].preempt_ms / 1.5)
    assert fast.heads[0].visible_other_heads == no_mod.heads[0].visible_other_heads
    hidden = inspect_visual(data, b, reference_dll, None, PlaybackContext.from_names("HD"))
    assert hidden.heads[0].fade_in_ms == pytest.approx(hidden.heads[0].preempt_ms * 0.4)
    hidden_max = hidden.summary.visible_opacity_sum.maximum
    normal_max = no_mod.summary.visible_opacity_sum.maximum
    assert hidden_max is not None and normal_max is not None and hidden_max < normal_max
