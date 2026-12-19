"""Reproduce the preliminary public example comparison, without saving beatmap files."""

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path

import httpx
import rosu_pp_py

from osu_skill_lab.analysis.circle_windows import measure_circle_windows
from osu_skill_lab.analysis.gameplay_segments import SegmentQuery
from osu_skill_lab.analysis.geometry import GeometryQuery, measure_effective_runs
from osu_skill_lab.analysis.models import ParsedBeatmap, ParserLimits
from osu_skill_lab.analysis.parser import BeatmapParseError, parse_osu
from osu_skill_lab.infrastructure.difficulty_engine import calculate_difficulty
from osu_skill_lab.infrastructure.reference_geometry import (
    PACKAGE_VERSION,
    UPSTREAM_REVISION,
    ReferenceGeometryError,
    decode_reference_geometry,
    inspect_gameplay,
    inspect_geometry,
    inspect_segments,
)


def window_comparison(
    source: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    baseline: GeometryQuery,
    votes: dict[str, int],
) -> dict[str, object]:
    objects = decode_reference_geometry(source, beatmap, reference_dll)
    report = measure_circle_windows(
        beatmap, objects, upstream_revision=UPSTREAM_REVISION, package_version=PACKAGE_VERSION
    )
    old = measure_effective_runs(
        beatmap,
        objects,
        baseline,
        upstream_revision=UPSTREAM_REVISION,
        package_version=PACKAGE_VERSION,
    )
    counts = {}
    longest = {}
    for kind in ("jump", "stream", "spaced_stream"):
        spans = [span for span in report.spans if span.candidate == kind]
        counts[kind] = len(spans)
        if spans:
            longest[kind] = asdict(max(spans, key=lambda span: span.note_count))
    jumps = [span for span in report.spans if span.candidate == "jump"]
    return {
        "version": report.algorithm_version,
        "sha256": report.source_sha256,
        "eligible_transitions": report.eligible_circle_transitions,
        "examined_transitions": report.examined_circle_transitions,
        "baseline_runs": len(old.runs),
        "baseline_runs_with_jump": sum(
            any(run.start_ms <= span.start_ms and span.end_ms <= run.end_ms for span in jumps)
            for run in old.runs
        ),
        "spans": counts,
        "longest_by_notes": longest,
        "visible_positive_checks": {
            tag: {"votes": votes[tag], "found_candidate": counts[kind] > 0}
            for tag, kind in (
                ("skillset/jumps", "jump"),
                ("skillset/streams", "stream"),
                ("streams/spaced streams", "spaced_stream"),
            )
            if votes.get(tag, 0) > 0
        },
    }


def fetch_pinned_map(client: httpx.Client, beatmap_id: int, sha256: str) -> bytes:
    limit = ParserLimits().max_file_bytes
    data = bytearray()
    with client.stream("GET", f"https://osu.ppy.sh/osu/{beatmap_id}") as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > limit:
                raise ValueError("input_too_large")
            data.extend(chunk)
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("revision_changed")
    return bytes(data)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("reference_dll", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--circle-windows", action="store_true", help="Compare local window rules")
    mode.add_argument(
        "--gameplay", action="store_true", help="Measure relative rhythm and traversal"
    )
    mode.add_argument(
        "--segments",
        action="store_true",
        help="Measure nonoverlapping 2s segments with visual context",
    )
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
            row: dict[str, object] = {"beatmap_id": beatmap_id}
            if "split" in example:
                row["split"] = example["split"]
            try:
                source = fetch_pinned_map(client, beatmap_id, example["sha256"])
                beatmap = parse_osu(source)
                diff = calculate_difficulty(source, beatmap)
                if diff.values is None:
                    raise ValueError(diff.error_code)
                if args.segments:
                    segments = inspect_segments(
                        source,
                        beatmap,
                        args.reference_dll,
                        SegmentQuery(window_ms=2000),
                        include_visual=True,
                    )
                    row.update(
                        sr=diff.values.star_rating,
                        version=segments.algorithm_version,
                        visual_version=segments.visual_algorithm_version,
                        sha256=segments.source_sha256,
                        windows=len(segments.segments),
                        map_objects=segments.total_map_objects,
                        segmented_objects=sum(s.summary.total_objects for s in segments.segments),
                        visual_anchors=sum(
                            s.visual_summary.anchors
                            for s in segments.segments
                            if s.visual_summary is not None
                        ),
                        pair_checks=segments.visual_pair_checks,
                    )
                elif args.gameplay:
                    gameplay = inspect_gameplay(source, beatmap, args.reference_dll)
                    row.update(
                        sr=diff.values.star_rating,
                        version=gameplay.algorithm_version,
                        sha256=gameplay.source_sha256,
                        summary=asdict(gameplay.summary),
                    )
                elif args.circle_windows:
                    row.update(sr=diff.values.star_rating)
                    row.update(
                        window_comparison(
                            source, beatmap, args.reference_dll, spatial, example["top_tag_votes"]
                        )
                    )
                else:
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
