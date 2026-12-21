"""Versioned catalogue profile evaluated by the existing CPU process."""

from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from osu_skill_lab.analysis import (
    gameplay,
    gameplay_segments,
    map_skills,
    pattern_candidates,
    skill_difficulty,
    skill_patterns,
    visual_context,
)
from osu_skill_lab.analysis.catalogue_segments import SegmentSnapshot, WindowValues
from osu_skill_lab.analysis.difficulty import DifficultySnapshot, canonical_sha256
from osu_skill_lab.analysis.models import ParsedBeatmap, Spinner
from osu_skill_lab.analysis.pattern_candidates import RULE
from osu_skill_lab.analysis.patterns import ANCHOR_TOLERANCE
from osu_skill_lab.infrastructure import difficulty_engine, reference_geometry

QUERY = gameplay_segments.SegmentQuery(window_ms=2000, step_ms=1000)
MAX_WINDOWS = 2048
MAX_CANDIDATES = 4096


def segment_configuration(
    legacy: bool = False, *, classification_version: str = map_skills.VERSION
) -> dict[str, object]:
    previous_classification = classification_version == map_skills.LEGACY_VERSION
    return {
        "schema_version": "catalogue-segments/1" if legacy else "catalogue-segments/4",
        **(
            {}
            if legacy
            else {
                "skill_rule": asdict(skill_patterns.SKILL_RULE),
                "jump_rule": asdict(skill_patterns.JUMP_RULE),
                "classification_version": classification_version,
                "min_pattern_notes": map_skills.MIN_NOTES,
                "tag_threshold": (
                    map_skills.LEGACY_THRESHOLD
                    if previous_classification
                    else map_skills.MIN_PERCENT / 100
                ),
                **(
                    {
                        "tag_metric": "difficulty_share",
                        "difficulty_attribution": skill_difficulty.configuration(),
                    }
                    if classification_version == map_skills.VERSION
                    else {}
                ),
                **(
                    {}
                    if previous_classification
                    else {
                        "leader_gap": map_skills.LEADER_GAP_PERCENT / 100,
                        "skills": {key: asdict(value) for key, value in map_skills.SKILLS.items()},
                    }
                ),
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
        "pattern_version": pattern_candidates.VERSION
        if legacy
        else skill_patterns.CATALOGUE_VERSION,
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
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    legacy: bool = False,
    *,
    difficulty: DifficultySnapshot | None = None,
) -> SegmentSnapshot:
    start = perf_counter()
    config = segment_configuration(legacy)
    identity = segment_identity(beatmap.source_sha256, beatmap.parser_version, config)
    error = None
    try:
        segments, patterns = reference_geometry.inspect_catalogue(
            data, beatmap, reference_dll, QUERY, legacy=legacy
        )
        if not legacy:
            patterns = replace(
                patterns,
                spans=tuple(
                    span
                    for span in patterns.spans
                    if span.note_count >= map_skills.MIN_NOTES
                    and span.note_count == span.end_index - span.start_index + 1
                    and not any(
                        isinstance(obj, Spinner)
                        for obj in beatmap.hit_objects[span.start_index : span.end_index + 1]
                    )
                ),
            )
        if len(segments.segments) > MAX_WINDOWS or len(patterns.spans) > MAX_CANDIDATES:
            error = "catalogue_row_limit"
        else:
            spans = patterns.spans
            shares: tuple[skill_difficulty.SkillDifficulty, ...] = ()
            if not legacy and spans:
                try:
                    profile = difficulty_engine.calculate_strain_profile(data, beatmap, difficulty)
                    spans, shares = skill_difficulty.attribute_difficulty(
                        tuple(obj.start_time_ms for obj in beatmap.hit_objects), spans, profile
                    )
                except ValueError:
                    error = "difficulty_attribution_unavailable"
            if error is None:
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
                    spans,
                    shares,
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
