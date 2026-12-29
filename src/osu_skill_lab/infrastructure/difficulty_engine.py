"""Pinned native calculator; only called after the selective reader validates input."""

import hashlib
import re
import time
from datetime import UTC, datetime
from importlib.metadata import version
from math import isfinite
from typing import Literal

import rosu_pp_py as rosu

from osu_skill_lab.analysis.difficulty import (
    DIFFICULTY_CONFIGURATION,
    DifficultyConfiguration,
    DifficultySnapshot,
    DifficultyValues,
    difficulty_identity,
)
from osu_skill_lab.analysis.models import HitCircle, ParsedBeatmap, Slider, Spinner
from osu_skill_lab.analysis.skill_difficulty import StrainProfile


def _bounded_input(beatmap: ParsedBeatmap) -> bool:
    """Conservative resource envelope before invoking the native decoder."""
    settings = beatmap.difficulty
    if not (0.1 <= settings.slider_multiplier <= 10 and 0.1 <= settings.slider_tick_rate <= 16):
        return False
    if any(
        abs(point.time_ms) > 86_400_000
        or (point.uninherited and not 1 <= point.beat_length <= 60_000)
        for point in beatmap.timing_points
    ):
        return False
    tick_budget = 0.0
    for hit in beatmap.hit_objects:
        if (
            abs(hit.start_time_ms) > 86_400_000
            or max(abs(hit.position.x), abs(hit.position.y)) > 8192
        ):
            return False
        if isinstance(hit, Spinner) and abs(hit.end_time_ms) > 86_400_000:
            return False
        if isinstance(hit, Slider):
            if (
                hit.spans > 64
                or hit.pixel_length > 65536
                or any(max(abs(p.x), abs(p.y)) > 8192 for p in hit.control_points)
            ):
                return False
            # Worst-case tick count using the minimum effective SV.
            tick_budget += hit.spans * (
                1 + hit.pixel_length * settings.slider_tick_rate / (10 * settings.slider_multiplier)
            )
            if tick_budget > 200_000:
                return False
    return True


def _timing_fields_supported(data: bytes, beatmap: ParsedBeatmap) -> bool:
    # The selective reader intentionally ignores three sample fields. A native decoder
    # can discard the entire timing point when one of those fields is malformed.
    lines = data.decode("utf-8-sig").splitlines()
    try:
        return all(
            all(
                re.fullmatch(r"[+-]?[0-9]+", field.strip()) is not None
                and -(2**31) <= int(field) < 2**31
                for field in lines[point.line_number - 1].split(",")[3:6]
            )
            for point in beatmap.timing_points
        )
    except ValueError:
        return False


def calculate_difficulty(
    data: bytes, beatmap: ParsedBeatmap, config: DifficultyConfiguration = DIFFICULTY_CONFIGURATION
) -> DifficultySnapshot:
    start = time.perf_counter()
    identity = difficulty_identity(beatmap.source_sha256, beatmap.parser_version, config)

    def result(
        status: Literal["complete", "unsupported", "failed"],
        error: str | None = None,
        values: DifficultyValues | None = None,
    ) -> DifficultySnapshot:
        return DifficultySnapshot(
            identity,
            beatmap.parser_version,
            config,
            status,
            error,
            values,
            (time.perf_counter() - start) * 1000,
            datetime.now(UTC),
        )

    if config != DIFFICULTY_CONFIGURATION:
        return result("unsupported", "unsupported_configuration")
    if hashlib.sha256(data).hexdigest() != beatmap.source_sha256:
        return result("failed", "input_identity_mismatch")
    if version("rosu-pp-py") != config.binding_version:
        return result("failed", "provider_version_mismatch")
    if not _bounded_input(beatmap):
        return result("unsupported", "engine_resource_envelope")
    if not beatmap.hit_objects:
        # 4.0.1 yields NaN aim/speed on an empty map; the official reference yields zeros.
        return result("unsupported", "engine_empty_map")
    if not _timing_fields_supported(data, beatmap):
        return result("unsupported", "engine_timing_fields")
    try:
        native = rosu.Beatmap(bytes=data)
        if native.mode != rosu.GameMode.Osu or native.version != beatmap.format_version:
            return result("unsupported", "engine_decode_mismatch")
        if (
            native.n_circles != sum(isinstance(hit, HitCircle) for hit in beatmap.hit_objects)
            or native.n_sliders != sum(isinstance(hit, Slider) for hit in beatmap.hit_objects)
            or native.n_spinners != sum(isinstance(hit, Spinner) for hit in beatmap.hit_objects)
        ):
            return result("unsupported", "engine_decode_mismatch")
        if native.is_suspicious():
            return result("unsupported", "engine_suspicious_input")
        attrs = rosu.Difficulty(mods=0, clock_rate=1.0, lazer=True).calculate(native)
        aim, speed, flashlight, slider_factor = (
            attrs.aim,
            attrs.speed,
            attrs.flashlight,
            attrs.slider_factor,
        )
        if aim is None or speed is None or flashlight is None or slider_factor is None:
            return result("failed", "engine_missing_attributes")
        if (
            not all(
                isfinite(value) and value >= 0
                for value in (attrs.stars, aim, speed, flashlight, slider_factor)
            )
            or not 0 <= attrs.max_combo <= 2**31 - 1
        ):
            return result("failed", "engine_invalid_attributes")
        values = DifficultyValues(
            attrs.stars, aim, speed, flashlight, slider_factor, attrs.max_combo
        )
        return result("complete", values=values)
    except Exception:
        return result("failed", "engine_calculation_failed")
    except BaseException as exc:
        # PyO3 panic exceptions inherit BaseException. Leave process cancellation alone.
        if type(exc).__module__ == "pyo3_runtime" and type(exc).__name__ == "PanicException":
            return result("failed", "engine_panic")
        raise


def calculate_strain_profile(
    data: bytes, beatmap: ParsedBeatmap, snapshot: DifficultySnapshot | None = None
) -> StrainProfile:
    """Read section peaks from the same pinned calculator as catalogue SR."""
    snapshot = snapshot or calculate_difficulty(data, beatmap)
    if (
        snapshot.status != "complete"
        or snapshot.values is None
        or snapshot.configuration != DIFFICULTY_CONFIGURATION
        or snapshot.identity_sha256
        != difficulty_identity(
            beatmap.source_sha256, beatmap.parser_version, DIFFICULTY_CONFIGURATION
        )
        or hashlib.sha256(data).hexdigest() != beatmap.source_sha256
        or version("rosu-pp-py") != DIFFICULTY_CONFIGURATION.binding_version
    ):
        raise ValueError("Pinned difficulty unavailable for attribution")
    try:
        native = rosu.Beatmap(bytes=data)
        strains = rosu.Difficulty(mods=0, clock_rate=1.0, lazer=True).strains(native)
        if strains.aim is None or strains.speed is None:
            raise ValueError("Native aim or speed peaks missing")
        return StrainProfile(
            tuple(strains.aim),
            tuple(strains.speed),
            snapshot.values.aim_difficulty,
            snapshot.values.speed_difficulty,
            strains.section_length,
        )
    except Exception as exc:
        raise ValueError("Native strain profile unavailable") from exc
    except BaseException as exc:
        if type(exc).__module__ == "pyo3_runtime" and type(exc).__name__ == "PanicException":
            raise ValueError("Native strain profile unavailable") from None
        raise
