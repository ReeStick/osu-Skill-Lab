"""Reproduce the preliminary public example comparison, without saving beatmap files."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import httpx
import rosu_pp_py

from osu_skill_lab.analysis.geometry import GeometryQuery
from osu_skill_lab.analysis.models import ParserLimits
from osu_skill_lab.analysis.parser import BeatmapParseError, parse_osu
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty
from osu_skill_lab.infrastructure.reference_geometry import ReferenceGeometryError, inspect_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("reference_dll", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    # These probes are fixed before inspecting the evaluation groups.
    temporal = GeometryQuery(min_notes=10, min_transitions_per_second=8)
    spatial = GeometryQuery(
        min_notes=10,
        min_transitions_per_second=8,
        min_median_spacing_radii=2,
        min_wide_fraction=0.5,
    )
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for example in manifest["examples"]:
            beatmap_id = int(example["beatmap_id"])
            row = {"beatmap_id": beatmap_id, "split": example["split"]}
            try:
                data = bytearray()
                with client.stream("GET", f"https://osu.ppy.sh/osu/{beatmap_id}") as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > ParserLimits().max_file_bytes:
                            raise ValueError("input_too_large")
                        data.extend(chunk)
                source = bytes(data)
                if hashlib.sha256(source).hexdigest() != example["sha256"]:
                    raise ValueError("revision_changed")
                beatmap = parse_osu(source)
                diff = calculate_difficulty(source, beatmap)
                if diff.values is None:
                    raise ValueError(diff.error_code)
                # The native map BPM is a single map-level baseline; SR is from the pinned port.
                bpm = rosu_pp_py.Beatmap(bytes=source).bpm
                report = inspect_geometry(source, beatmap, args.reference_dll, temporal)
                narrower = [run for run in report.runs if run.matches(spatial)]
                row.update(
                    bpm=bpm,
                    sr=diff.values.star_rating,
                    map_baseline=160 <= bpm <= 240 and diff.values.star_rating >= 4,
                    temporal_matches=len(report.runs),
                    spatial_matches=len(narrower),
                    examples=[
                        {
                            "start_ms": run.start_ms,
                            "end_ms": run.end_ms,
                            "notes": run.note_count,
                            "rate": run.transitions_per_second,
                            "spacing": run.median_spacing_radii,
                            "median_turn_radians": run.median_turn_radians,
                        }
                        for run in narrower[:3]
                    ],
                )
            except BeatmapParseError as exc:
                row["error"] = exc.code
            except (ReferenceGeometryError, ValueError) as exc:
                row["error"] = str(exc)
            except httpx.HTTPError as exc:
                row["error"] = type(exc).__name__
            print(json.dumps(row, allow_nan=False))
            time.sleep(0.5)


if __name__ == "__main__":
    main()
