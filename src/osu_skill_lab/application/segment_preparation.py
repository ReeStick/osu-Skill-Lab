"""Versioned catalogue profile evaluated by the existing CPU process."""

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from osu_skill_lab.analysis import (
    gameplay,
    gameplay_segments,
    pattern_candidates,
    skill_patterns,
    skill_ranking,
    visual_context,
)
from osu_skill_lab.analysis.catalogue_segments import SegmentSnapshot, WindowValues
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.pattern_candidates import RULE
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE
from osu_skill_lab.infrastructure import reference_geometry

QUERY = gameplay_segments.SegmentQuery(window_ms=2000, step_ms=1000)
MAX_WINDOWS = 2048
MAX_CANDIDATES = 4096


def segment_configuration(legacy: bool = False) -> dict[str, object]:
    return {
        "schema_version": "catalogue-segments/1" if legacy else "catalogue-segments/2",
        **(
            {}
            if legacy
            else {
                "skill_rule": asdict(skill_patterns.SKILL_RULE),
                "ranking_version": skill_ranking.VERSION,
            }
        ),
        "provider": "ppy.osu.Game.Rulesets.Osu",
        "package_version": reference_geometry.PACKAGE_VERSION,
        "upstream_revision": reference_geometry.UPSTREAM_REVISION,
        "gameplay_version": gameplay.VERSION,
        "gameplay_schema": gameplay.REFERENCE_SCHEMA,
        "segment_version": gameplay_segments.VERSION,
        "visual_version": visual_context.VERSION,
        "visual_schema": visual_context.REFERENCE_SCHEMA,
        "pattern_version": pattern_candidates.VERSION if legacy else skill_patterns.VERSION,
        "pattern_rule": asdict(RULE),
        "interval_tolerance": ANCHOR_TOLERANCE,
        "query": asdict(QUERY),
        "max_windows": MAX_WINDOWS,
        "max_candidates": MAX_CANDIDATES,
        "ruleset": 0,
        "mods": 0,
        "clock_rate": 1.0,
    }


def segment_identity(source_sha256: str, parser_version: str, config: dict[str, object]) -> str:
    return canonical_sha256(
        {
            "source_sha256": source_sha256,
            "parser_version": parser_version,
            "config": config,
        }
    ).hex()


def prepare_segments(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, legacy: bool = False
) -> SegmentSnapshot:
    start = perf_counter()
    config = segment_configuration(legacy)
    identity = segment_identity(beatmap.source_sha256, beatmap.parser_version, config)
    error = None
    try:
        segments, patterns = reference_geometry.inspect_catalogue(
            data, beatmap, reference_dll, QUERY, legacy=legacy
        )
        if len(segments.segments) > MAX_WINDOWS or len(patterns.spans) > MAX_CANDIDATES:
            error = "catalogue_row_limit"
        else:
            return SegmentSnapshot(
                identity,
                beatmap.parser_version,
                config,
                "complete",
                None,
                (perf_counter() - start) * 1000,
                datetime.now(UTC),
                segments.total_map_objects,
                patterns.examined_circle_transitions,
                patterns.eligible_circle_transitions,
                patterns.examined_slider_transitions,
                patterns.eligible_slider_transitions,
                tuple(WindowValues.from_segment(s) for s in segments.segments),
                patterns.spans,
            )
    except reference_geometry.ReferenceGeometryError:
        error = "reference_geometry_unavailable"
    except ValueError:
        error = "segment_measurement_unavailable"
    return SegmentSnapshot(
        identity,
        beatmap.parser_version,
        config,
        "failed",
        error,
        (perf_counter() - start) * 1000,
        datetime.now(UTC),
        None,
        None,
        None,
        None,
        None,
    )
