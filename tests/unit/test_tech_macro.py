import json
import os
from pathlib import Path
from random import Random

import pytest

from osu_skill_lab.analysis.skill_difficulty import StrainProfile
from osu_skill_lab.analysis.tech_macro import VERSION, TechComparison, compare_tech
from osu_skill_lab.cli import main

from .test_gameplay import circle_input, synthetic


def varied_positions() -> list[tuple[int, int]]:
    # Pairs of close heads with a different direction and jump between pairs.
    rng = Random(4)
    points = []
    for _ in range(32):
        x, y = rng.randint(80, 432), rng.randint(80, 304)
        dx, dy = rng.choice([(35, 0), (-35, 0), (0, 35), (0, -35)])
        points.extend([(x, y), (x + dx, y + dy)])
    return points


def evaluate(
    points: list[tuple[int, int]], *, flat: bool = False, breaks: bool = False
) -> TechComparison:
    targets = [
        (x, y, i * 100 + (i // 16 * 800 if breaks else 0)) for i, (x, y) in enumerate(points)
    ]
    raw, objects, movement = circle_input(targets)
    game = synthetic(raw, objects, movement)
    count = (targets[-1][2] + 399) // 400
    peaks = tuple(50.0 if not flat and 6 <= i <= 9 else 1.0 for i in range(count))
    return compare_tech(game, objects, StrainProfile(peaks, peaks, 3.0, 3.0, 400))


def test_shape_changes_at_constant_tempo_require_a_peak() -> None:
    points = varied_positions()
    report = evaluate(points)
    assert not report.tech.is_candidate
    macro = report.macro_tech
    assert macro.is_candidate and macro.identity_sha256 != report.identity_sha256
    assert macro.configuration["version"] == VERSION
    example = macro.examples[0]
    assert example.signals == ("shape_control",)
    assert example.repetition.rhythm_mismatch == 0
    assert example.repetition.shape_mismatch > 0.55
    assert example.local_windows == 0
    assert example.peak_multiple > 1.5
    assert (example.start_ms, example.end_ms) == (2400, 4800)
    assert (example.peak_start_ms, example.peak_end_ms) == (3200, 4000)
    assert not evaluate(points, flat=True).macro_tech.examples
    assert not evaluate(points, breaks=True).macro_tech.examples
    assert not evaluate(points[:24]).macro_tech.examples


def test_repeated_motif_fails_even_with_peak_and_varied_local_spacing() -> None:
    motif = varied_positions()[:8]
    repeated = evaluate(motif * 8).macro_tech
    assert not repeated.is_candidate
    assert repeated.matching_windows == repeated.peak_transitions == 0
    assert repeated.difficulty_share == 0


def test_mirrors_preserve_shape_and_peaks_are_accounted_once() -> None:
    points = varied_positions()
    direct = evaluate(points).macro_tech
    mirror = evaluate([(512 - x, y) for x, y in points]).macro_tech
    assert mirror.identity_sha256 != direct.identity_sha256
    assert mirror.examples == direct.examples
    assert direct.matching_windows == 4
    assert direct.peak_transitions == 20
    assert direct.examples[0].peak_share < direct.difficulty_share < 1
    assert direct.difficulty_share == pytest.approx(mirror.difficulty_share)


def test_cli_comparison_preserves_local_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    path = tmp_path / "synthetic.osu"
    raw, _, _ = circle_input([(x, y, 100 * i) for i, (x, y) in enumerate(varied_positions())])
    path.write_bytes(raw)
    args = ["inspect-tech", str(path), "--reference-dll", dll]
    assert main(args) == 0
    old = json.loads(capsys.readouterr().out)
    assert main([*args, "--macro"]) == 0
    new = json.loads(capsys.readouterr().out)
    assert new.pop("macro_tech")["configuration"]["version"] == VERSION
    assert new == old
