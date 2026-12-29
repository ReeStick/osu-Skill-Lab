import json
import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.performance import ScoreScenario
from osu_skill_lab.analysis.playback import PlaybackContext
from osu_skill_lab.cli import main
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty
from osu_skill_lab.infrastructure.official_engine import calculate_official

from .test_difficulty import fixture


@pytest.fixture
def current_engine() -> tuple[str, Path]:
    path = os.getenv("OSU_CURRENT_REFERENCE_DLL")
    if not path:
        pytest.skip("Set OSU_CURRENT_REFERENCE_DLL for the pinned current engine")
    return os.getenv("OSU_CURRENT_DOTNET", "dotnet"), Path(path)


def test_official_reading_strains_and_score_identity(current_engine: tuple[str, Path]) -> None:
    dotnet, dll = current_engine
    data = fixture("jumps")
    beatmap = parse_osu(data)
    old = calculate_difficulty(data, beatmap)
    full = calculate_official(
        data, beatmap, dll, dotnet=dotnet, include_strains=True, perfect_score=True
    )
    v = full.difficulty.values
    assert v is not None and v.reading_difficulty is not None and v.reading_difficulty > 0
    assert v.flashlight_difficulty is None
    assert old.values is not None and old.values.reading_difficulty is None
    assert full.difficulty.identity_sha256 != old.identity_sha256
    assert full.strains is not None and len(full.strains) == 11
    assert full.strains[0].target_index == 1
    assert full.performance is not None and full.performance.accuracy == 1
    assert full.performance.values.reading_pp > 0
    imperfect = calculate_official(
        data,
        beatmap,
        dll,
        dotnet=dotnet,
        score=ScoreScenario(10, 1, 0, 1, 8, 0, 0, 0),
    )
    assert imperfect.difficulty.identity_sha256 == full.difficulty.identity_sha256
    assert imperfect.performance is not None
    assert imperfect.performance.identity_sha256 != full.performance.identity_sha256
    assert imperfect.performance.values.total_pp < full.performance.values.total_pp
    assert imperfect.performance.accuracy == pytest.approx((10 * 300 + 100) / (12 * 300))
    fast = calculate_official(
        data, beatmap, dll, dotnet=dotnet, playback=PlaybackContext.from_names("HD,DT", 1.35)
    )
    assert fast.difficulty.configuration.clock_rate == 1.35
    assert fast.difficulty.identity_sha256 != full.difficulty.identity_sha256


def test_score_slider_statistics_and_invalid_scenario(current_engine: tuple[str, Path]) -> None:
    dotnet, dll = current_engine
    data = fixture("slider")
    beatmap = parse_osu(data)
    full = calculate_official(data, beatmap, dll, dotnet=dotnet, perfect_score=True)
    assert full.performance is not None
    assert full.performance.maximum_large_ticks == full.performance.maximum_slider_tails == 1
    missed_ticks = calculate_official(
        data,
        beatmap,
        dll,
        dotnet=dotnet,
        score=ScoreScenario(1, 0, 0, 0, 1, 0, 1, 0),
    )
    assert missed_ticks.performance is not None
    assert missed_ticks.performance.accuracy == pytest.approx(300 / 480)
    with pytest.raises(ValueError, match="score_statistics_out_of_range"):
        calculate_official(
            data,
            beatmap,
            dll,
            dotnet=dotnet,
            score=ScoreScenario(2, 0, 0, 0, 1, 0, 1, 0),
        )


def test_current_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], current_engine: tuple[str, Path]
) -> None:
    dotnet, dll = current_engine
    path = tmp_path / "example.osu"
    path.write_bytes(fixture("jumps"))
    assert (
        main(
            [
                "inspect-official",
                str(path),
                "--reference-dll",
                str(dll),
                "--dotnet",
                dotnet,
                "--perfect-score",
                "--strains",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["difficulty"]["configuration"]["engine_version"] == "2026.1204.0"
    assert report["performance"]["schema_version"] == "osu-performance/1"
