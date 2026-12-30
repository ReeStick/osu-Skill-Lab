"""Inspect a single v14 NoMod input, without any catalogue writes."""

from dataclasses import asdict
from pathlib import Path

from osu_skill_lab.analysis import skill_profile as sp
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.map_skills import MIN_NOTES
from osu_skill_lab.analysis.models import ParsedBeatmap, Spinner
from osu_skill_lab.analysis.skill_patterns import catalogue_patterns
from osu_skill_lab.application.segment_preparation import segment_configuration
from osu_skill_lab.infrastructure.difficulty_engine import calculate_strain_profile
from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay


def inspect_skills(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, compare_nine: bool = False
) -> dict[str, object]:
    gameplay = inspect_gameplay(data, beatmap, reference_dll)
    profile = calculate_strain_profile(data, beatmap)
    objects = beatmap.hit_objects
    times = tuple(o.start_time_ms for o in objects)
    heads = sum(not isinstance(o, Spinner) for o in objects)
    config = dict(
        segment_configuration(),
        profile_version=sp.VERSION,
        peak_ms=sp.PEAK_MS,
        active=sp.ACTIVE,
        compare_nine=compare_nine,
    )
    result: dict[str, object] = dict(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        version=sp.VERSION,
        configuration_sha256=canonical_sha256(config).hex(),
        peak_ms=sp.PEAK_MS,
        active_tags=tuple(sp.ACTIVE),
    )
    for nine in [False, True] if compare_nine else [False]:
        patterns = catalogue_patterns(beatmap, gameplay, nine_note_streams=nine)
        spans = tuple(
            s
            for s in patterns.spans
            if s.note_count >= MIN_NOTES
            and s.note_count == s.end_index - s.start_index + 1
            and not any(isinstance(o, Spinner) for o in objects[s.start_index : s.end_index + 1])
        )
        result["experimental_nine" if nine else "families"] = [
            asdict(r) for r in sp.classify(times, heads, spans, profile)
        ]
    return result
