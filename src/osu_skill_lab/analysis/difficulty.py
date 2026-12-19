"""Versioned contract for local osu!standard difficulty snapshots."""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class DifficultyConfiguration:
    provider: str = "rosu-pp-py"
    binding_version: str = "4.0.2"
    engine_version: str = "4.0.1"
    engine_revision: str = "27a67242cad155a2767f5a25a423ca4ec3e3c274"
    upstream_revision: str = "28c846b4d9366484792e27f4729cd1afa2cdeb66"
    adapter_version: str = "rosu-standard/1"
    schema_version: str = "osu-difficulty/1"
    decoder_version: str = "rosu-map/0.2.1"
    ruleset: int = 0
    mods: int = 0
    clock_rate: float = 1.0
    lazer: bool = True
    reading_supported: bool = False


DIFFICULTY_CONFIGURATION = DifficultyConfiguration()


def canonical_sha256(value: object) -> bytes:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).digest()


def difficulty_identity(
    source_sha256: str, parser_version: str, config: DifficultyConfiguration
) -> str:
    return canonical_sha256(
        {"source_sha256": source_sha256, "parser_version": parser_version, "config": asdict(config)}
    ).hex()


@dataclass(frozen=True, slots=True)
class DifficultyValues:
    star_rating: float
    aim_difficulty: float
    speed_difficulty: float
    flashlight_difficulty: float | None
    slider_factor: float
    max_combo: int
    reading_difficulty: float | None = None


@dataclass(frozen=True, slots=True)
class DifficultySnapshot:
    identity_sha256: str
    parser_version: str
    configuration: DifficultyConfiguration
    status: Literal["complete", "unsupported", "failed"]
    error_code: str | None
    values: DifficultyValues | None
    elapsed_ms: float
    computed_at: datetime
