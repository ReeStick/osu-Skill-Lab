"""On-demand experimental Tech analysis for one exact NoMod file."""

from pathlib import Path

from osu_skill_lab.analysis.gameplay import measure_gameplay
from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.tech import TechReport, local_windows, summarize_tech
from osu_skill_lab.analysis.tech_macro import compare_tech
from osu_skill_lab.infrastructure import difficulty_engine, reference_geometry


def inspect_tech(
    data: bytes, beatmap: ParsedBeatmap, reference_dll: Path, *, macro: bool = False
) -> TechReport:
    objects, movement = reference_geometry.decode_gameplay(data, beatmap, reference_dll)
    game = measure_gameplay(
        beatmap,
        objects,
        movement,
        upstream_revision=reference_geometry.UPSTREAM_REVISION,
        package_version=reference_geometry.PACKAGE_VERSION,
    )
    profile = difficulty_engine.calculate_strain_profile(data, beatmap)
    if macro:
        return compare_tech(game, objects, profile)
    return summarize_tech(game, objects, profile, local_windows(game, objects))
