"""On-demand experimental Tech analysis for one exact NoMod file."""

from pathlib import Path

from osu_skill_lab.analysis.models import ParsedBeatmap
from osu_skill_lab.analysis.tech import TechReport, measure_tech
from osu_skill_lab.infrastructure import difficulty_engine, reference_geometry


def inspect_tech(data: bytes, beatmap: ParsedBeatmap, reference_dll: Path) -> TechReport:
    objects, movement = reference_geometry.decode_gameplay(data, beatmap, reference_dll)
    return measure_tech(
        beatmap,
        objects,
        movement,
        difficulty_engine.calculate_strain_profile(data, beatmap),
        upstream_revision=reference_geometry.UPSTREAM_REVISION,
        package_version=reference_geometry.PACKAGE_VERSION,
    )
