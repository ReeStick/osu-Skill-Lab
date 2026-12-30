import json
import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.skill_patterns import retain_nine_note_bursts
from osu_skill_lab.analysis.skill_profile import ACTIVE, TAXONOMY, classify, peak_share, role
from osu_skill_lab.cli import main
from tests.unit.test_difficulty import HEADER
from tests.unit.test_skill_difficulty import span


def test_supported_families_and_roles() -> None:
    names = [k for group in TAXONOMY.values() for k in group]
    assert len(set(names)) == len(names) == 14
    assert set(ACTIVE) <= set(names)
    assert role(False, 0.1) == "secondary"
    assert role(False, 0.099) == "present"


def test_strength_uses_union_and_peak_does_not_veto() -> None:
    times = tuple(float(i * 100) for i in range(21))
    profile = StrainProfile((1, 1, 1, 1, 100), (1, 1, 1, 1, 100), 3, 3, 400)
    spans = (span("jump", 0, 15), span("burst", 16, 20), span("spaced_burst", 16, 20))
    heavy, light = classify(times, 21, spans, profile)
    assert (heavy.tag, heavy.role, heavy.episodes) == ("bursts", "primary", 1)
    assert heavy.subtypes == ("spaced_burst",)
    assert heavy.outside_peak_share == pytest.approx(0)
    assert heavy.note_coverage == pytest.approx(5 / 21)
    assert light.role == "present"
    assert classify(times, 21, (), profile) == ()


def test_exclusive_window_end() -> None:
    assert peak_share((0.0, 100.0, 4100.0), [(0, 2)], lambda a, b: (0.25, 0.25)) == 0.5
    assert peak_share((0.0, 100.0, 4099.0), [(0, 2)], lambda a, b: (0.25, 0.25)) == 1.0


@pytest.mark.parametrize(
    ("size", "base", "nine"),
    [(8, "bursts", "bursts"), (9, "bursts", "streams"), (10, "streams", "streams")],
)
def test_length_comparison(
    size: int, base: str, nine: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned reference")
    source = tmp_path / "test.osu"
    source.write_text(
        HEADER + "\n".join(f"{100 + i * 25},100,{1000 + i * 100},1,0" for i in range(size)),
        encoding="utf-8",
    )
    assert main(["inspect-skills", str(source), "--reference-dll", dll, "--compare-nine"]) == 0
    profile = json.loads(capsys.readouterr().out)
    assert [r["tag"] for r in profile["families"]] == [base]
    assert [r["tag"] for r in profile["experimental_nine"]] == [nine]
    assert profile["experimental_nine_with_bursts"] == profile["experimental_nine"]


def test_restore_only_unmatched_nine_head_bursts() -> None:
    regular = span("burst", 0, 8)
    spaced = span("spaced_burst", 0, 8)
    promoted = span("stream", 12, 20)
    short = span("burst", 22, 29)
    baseline = (regular, spaced, span("burst", 12, 20), span("spaced_burst", 12, 20), short)
    assert retain_nine_note_bursts(baseline, (promoted, short)) == (
        regular,
        spaced,
        promoted,
        short,
    )


def test_ninth_slider_head_is_not_lost(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL")
    source = tmp_path / "terminal.osu"
    source.write_text(
        HEADER
        + "".join(f"{60 + 25 * i},140,{1000 + i * 100},1,0\n" for i in range(8))
        + "260,140,1800,2,0,L|320:140,1,60\n",
        encoding="utf-8",
    )
    assert main(["inspect-skills", str(source), "--reference-dll", dll, "--compare-nine"]) == 0
    profile = json.loads(capsys.readouterr().out)
    assert profile["experimental_nine"] == []
    assert profile["experimental_nine_with_bursts"] == profile["families"]
    assert profile["families"][0]["tag"] == "bursts"
