import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from osu_skill_lab.analysis.difficulty import (
    DIFFICULTY_CONFIGURATION,
    difficulty_identity,
)
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty

HEADER = (
    "osu file format v14\n[General]\nMode:0\nStackLeniency:0.7\n"
    "[Difficulty]\nHPDrainRate:5\nCircleSize:4\nOverallDifficulty:8\n"
    "ApproachRate:9\nSliderMultiplier:1.4\nSliderTickRate:1\n"
    "[TimingPoints]\n0,500,4,0,0,100,1,0\n[HitObjects]\n"
)


CASES = {
    "empty": "",
    "circle": "100,100,1000,1,0\n",
    "series": "\n".join(f"{100 + i * 25},100,{1000 + i * 125},1,0" for i in range(12)),
    "jumps": "\n".join(f"{100 + 300 * (i % 2)},100,{1000 + i * 150},1,0" for i in range(12)),
    "slider": "100,100,1000,2,0,L|240:100,2,140\n",
    "slider_transition": (
        "100,100,1000,2,0,L|240:100,1,140\n240,100,1600,1,0\n240,100,1725,1,0\n300,100,1850,1,0\n"
    ),
}


def fixture(name: str) -> bytes:
    return (HEADER + CASES[name] + "\n").encode()


@pytest.mark.parametrize("name", CASES)
def test_pinned_engine_against_official_reference(name: str) -> None:
    reference = json.loads(
        (Path(__file__).parents[1] / "reference" / "difficulty-expected.json").read_text()
    )[name]
    data = fixture(name)
    assert reference["sha256"] == hashlib.sha256(data).hexdigest()
    result = calculate_difficulty(data, parse_osu(data))
    if name == "empty":
        assert reference["stars"] == 0
        assert result.status == "unsupported"
        assert result.error_code == "engine_empty_map"
        assert result.values is None
        return
    assert result.status == "complete", result.error_code
    assert result.values is not None
    for field, key in (
        ("star_rating", "stars"),
        ("aim_difficulty", "aim"),
        ("speed_difficulty", "speed"),
        ("flashlight_difficulty", "flashlight"),
        ("slider_factor", "slider_factor"),
    ):
        assert getattr(result.values, field) == pytest.approx(reference[key], rel=1e-5, abs=1e-7)
    assert result.values.max_combo == reference["max_combo"]
    repeated = calculate_difficulty(data, parse_osu(data))
    assert repeated.values == result.values
    assert repeated.identity_sha256 == result.identity_sha256
    assert not result.configuration.reading_supported


def test_identity_changes_with_engine_input_and_context() -> None:
    config = DIFFICULTY_CONFIGURATION
    base = difficulty_identity("a" * 64, "parser/1", config)
    assert base != difficulty_identity("b" * 64, "parser/1", config)
    assert base != difficulty_identity("a" * 64, "parser/2", config)
    for changed in (
        replace(config, adapter_version="next"),
        replace(config, engine_version="next"),
        replace(config, mods=16),
        replace(config, clock_rate=1.5),
        replace(config, lazer=False),
    ):
        assert base != difficulty_identity("a" * 64, "parser/1", changed)
    data = fixture("series")
    assert (
        calculate_difficulty(data, parse_osu(data), replace(config, mods=16)).status
        == "unsupported"
    )


def test_selective_input_and_native_rejection_keep_basic_features() -> None:
    source = (Path(__file__).parents[1] / "fixtures" / "analytic-v14.osu").read_bytes()
    candidate = prepare_analysis(source, True)
    assert isinstance(candidate, PreparedAnalysis)
    assert candidate.features.hit_object_count == 4
    assert candidate.engine_difficulty is not None
    assert candidate.engine_difficulty.status == "unsupported"
    assert candidate.engine_difficulty.values is None


def test_resource_limits() -> None:
    data = (HEADER + "100,100,1000000000,1,0\n").encode()
    snapshot = calculate_difficulty(data, parse_osu(data))
    assert snapshot.error_code == "engine_resource_envelope"
    assert snapshot.values is None
