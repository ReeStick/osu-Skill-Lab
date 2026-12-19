"""Offline adapter for the pinned official .NET research executable."""

import json
import subprocess
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from osu_skill_lab.analysis.gameplay import (
    REFERENCE_SCHEMA,
    EngineMovement,
    GameplayObject,
    GameplayReport,
    measure_gameplay,
)
from osu_skill_lab.analysis.geometry import (
    EffectiveObject,
    GeometryQuery,
    GeometryReport,
    measure_effective_runs,
)
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty

UPSTREAM_REVISION = "28c846b4d9366484792e27f4729cd1afa2cdeb66"
PACKAGE_VERSION = "2025.1013.0"


class ReferenceGeometryError(ValueError):
    pass


def _reference_report(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, *, gameplay: bool = False
) -> dict[str, object]:
    # Reuse the native envelope and decoding check before calling another decoder.
    difficulty = calculate_difficulty(data, beatmap)
    if difficulty.status != "complete" and difficulty.error_code != "engine_empty_map":
        raise ReferenceGeometryError(difficulty.error_code or "difficulty_unavailable")
    try:
        command = ["dotnet", str(reference_dll.resolve(strict=True))]
        if gameplay:
            command.append("--gameplay")
        proc = subprocess.run(
            command,
            input=data,
            capture_output=True,
            check=True,
            timeout=60,
        )
        report: dict[str, object] = json.loads(proc.stdout)
        if (
            report["sha256"] != beatmap.source_sha256
            or report["version"] != 20250306
            or report["upstream_revision"] != UPSTREAM_REVISION
            or report["package_version"] != PACKAGE_VERSION
        ):
            raise ReferenceGeometryError("reference_identity_mismatch")
        return report
    except ReferenceGeometryError:
        raise
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, ValidationError):
        raise ReferenceGeometryError("reference_geometry_unavailable") from None


def decode_reference_geometry(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path
) -> tuple[EffectiveObject, ...]:
    report = _reference_report(data, beatmap, reference_dll)
    try:
        return TypeAdapter(tuple[EffectiveObject, ...]).validate_python(report["geometry"])
    except (KeyError, ValidationError):
        raise ReferenceGeometryError("reference_geometry_unavailable") from None


def inspect_gameplay(data: bytes, beatmap: ParsedBeatmap, reference_dll: Path) -> GameplayReport:
    report = _reference_report(data, beatmap, reference_dll, gameplay=True)
    if report.get("gameplay_schema") != REFERENCE_SCHEMA:
        raise ReferenceGeometryError("reference_gameplay_schema_mismatch")
    try:
        objects = TypeAdapter(tuple[GameplayObject, ...]).validate_python(report["geometry"])
        preprocessing = TypeAdapter(tuple[EngineMovement, ...]).validate_python(
            report["preprocessing"]
        )
        return measure_gameplay(
            beatmap,
            objects,
            preprocessing,
            upstream_revision=UPSTREAM_REVISION,
            package_version=PACKAGE_VERSION,
        )
    except (KeyError, ValueError):
        raise ReferenceGeometryError("reference_gameplay_unavailable") from None


def inspect_geometry(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, query: GeometryQuery
) -> GeometryReport:
    objects = decode_reference_geometry(data, beatmap, reference_dll)
    try:
        return measure_effective_runs(
            beatmap,
            objects,
            query,
            upstream_revision=UPSTREAM_REVISION,
            package_version=PACKAGE_VERSION,
        )
    except ValueError:
        raise ReferenceGeometryError("reference_geometry_unavailable") from None
