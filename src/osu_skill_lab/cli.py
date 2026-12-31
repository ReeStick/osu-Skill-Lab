"""CLI commands; importing this module does not configure or connect to a database."""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, fields
from pathlib import Path

from osu_skill_lab.analysis.gameplay_segments import SegmentQuery
from osu_skill_lab.analysis.geometry import GeometryQuery
from osu_skill_lab.analysis.models import ParserLimits
from osu_skill_lab.analysis.parser import BeatmapParseError, parse_osu
from osu_skill_lab.analysis.patterns import (
    MIN_SERIES_NOTES,
    SeriesQuery,
    inspect_intervals,
    inspect_patterns,
)
from osu_skill_lab.analysis.playback import NOMOD, PlaybackContext
from osu_skill_lab.analysis.summary import summarize_beatmap
from osu_skill_lab.analysis.time_range import TimeRange
from osu_skill_lab.infrastructure.osz import ArchiveError, extract_osz


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="osu-skill-lab")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "reclassify-catalogue",
        help="Rebuild historical note-based v2 tags from compatible v1 measurements",
    )
    extract = commands.add_parser("extract-osz", help="Extract only .osu files from local .osz")
    extract.add_argument("source", type=Path, help="One archive or a directory (non-recursive)")
    extract.add_argument("--output-dir", type=Path, default=Path("data/unpacked_osu_maps"))
    inspect = commands.add_parser("inspect-osu", help="Summarize analytical fields of .osu v14")
    inspect.add_argument("source", type=Path, help="One .osu file or a directory")
    inspect.add_argument("--recursive", action="store_true", help="Search nested directories")
    intervals = commands.add_parser(
        "inspect-intervals", help="Measure regular circle runs in milliseconds, independent of BPM"
    )
    intervals.add_argument("source", type=Path, help="One .osu file or a directory")
    intervals.add_argument("--recursive", action="store_true", help="Search nested directories")
    geometry = commands.add_parser(
        "inspect-geometry",
        help="Research circle runs with effective geometry from the pinned .NET reference",
    )
    geometry.add_argument("source", type=Path)
    geometry.add_argument("--recursive", action="store_true")
    geometry.add_argument("--reference-dll", type=Path, required=True)
    geometry.add_argument("--min-notes", type=int, default=MIN_SERIES_NOTES)
    geometry.add_argument("--min-rate", type=float, default=0.0, help="Transitions per second")
    geometry.add_argument("--min-spacing-radii", type=float, default=0.0)
    geometry.add_argument("--min-wide-fraction", type=float, default=0.0)
    geometry.add_argument("--wide-spacing-radii", type=float, default=2.0)
    windows = commands.add_parser(
        "inspect-circle-windows", help="Find local jump and stream candidates in NoMod circle runs"
    )
    windows.add_argument("source", type=Path)
    windows.add_argument("--recursive", action="store_true")
    windows.add_argument("--reference-dll", type=Path, required=True)
    gameplay = commands.add_parser(
        "inspect-gameplay", help="Measure relative rhythm, geometry and effective slider traversal"
    )
    gameplay.add_argument("source", type=Path)
    gameplay.add_argument("--recursive", action="store_true")
    gameplay.add_argument("--reference-dll", type=Path, required=True)
    gameplay.add_argument(
        "--summary-only", action="store_true", help="Omit per-transition and per-slider rows"
    )
    segments = commands.add_parser(
        "inspect-segments", help="Measure local rhythm, movement and occupied time in a range"
    )
    segments.add_argument("source", type=Path)
    segments.add_argument("--recursive", action="store_true")
    segments.add_argument("--reference-dll", type=Path, required=True)
    segments.add_argument("--range-ms", nargs=2, type=float, metavar=("START", "END"))
    segments.add_argument("--window-ms", type=float)
    segments.add_argument("--step-ms", type=float)
    segments.add_argument("--load-half-life-ms", type=float, default=1000.0)
    segments.add_argument(
        "--include-visual", action="store_true", help="Include head visibility summaries"
    )
    visual = commands.add_parser(
        "inspect-visual", help="Measure scheduled head visibility and overlapping circles"
    )
    visual.add_argument("source", type=Path)
    visual.add_argument("--recursive", action="store_true")
    visual.add_argument("--reference-dll", type=Path, required=True)
    visual.add_argument("--range-ms", nargs=2, type=float, metavar=("START", "END"))
    visual.add_argument("--summary-only", action="store_true", help="Omit per-head rows")
    official = commands.add_parser(
        "inspect-official", help="Official 2026 difficulty, optional strains and explicit score PP"
    )
    official.add_argument("source", type=Path)
    official.add_argument("--reference-dll", type=Path, required=True)
    official.add_argument("--dotnet", default="dotnet")
    official.add_argument("--strains", action="store_true")
    score = official.add_mutually_exclusive_group()
    score.add_argument("--perfect-score", action="store_true")
    score.add_argument("--score-json", type=Path)
    official.add_argument(
        "--store", action="store_true", help="Persist scalar snapshots in configured database"
    )
    candidates = commands.add_parser(
        "inspect-pattern-candidates", help="Research circle and slider pattern candidates v2"
    )
    candidates.add_argument("source", type=Path)
    candidates.add_argument("--recursive", action="store_true")
    candidates.add_argument("--reference-dll", type=Path, required=True)
    skills = commands.add_parser(
        "inspect-skills", help="Rank NoMod pattern families by difficulty share"
    )
    skills.add_argument("source", type=Path)
    skills.add_argument(
        "--candidates", action="store_true", help="Inspect experimental skill evidence"
    )
    skills.add_argument("--reference-dll", type=Path, required=True)
    skills.add_argument(
        "--compare-nine",
        action="store_true",
        help="Compare nine-head streams with and without retaining unmatched bursts",
    )
    tech = commands.add_parser(
        "inspect-tech", help="Find experimental Tech and Slider Tech candidates in v14 NoMod"
    )
    tech.add_argument("source", type=Path)
    tech.add_argument("--recursive", action="store_true")
    tech.add_argument("--reference-dll", type=Path, required=True)
    tech.add_argument("--macro", action="store_true", help="Compare 25-head Tech at strain peaks")
    for command in (gameplay, segments, visual, official, candidates):
        command.add_argument("--mods", default="NM", help="Comma-separated EZ, HD, HR, DT, HT")
        command.add_argument("--clock-rate", type=float)
    patterns = commands.add_parser(
        "inspect-patterns", help="Legacy 1/4 beat filter (red BPM), no skill classification"
    )
    patterns.add_argument("source", type=Path, help="One .osu file or a directory")
    patterns.add_argument("--recursive", action="store_true", help="Search nested directories")
    patterns.add_argument("--min-notes", type=int, default=MIN_SERIES_NOTES)
    patterns.add_argument("--min-bpm", type=float, default=0)
    patterns.add_argument("--max-bpm", type=float)
    patterns.add_argument("--min-spacing-px", type=float, default=0)
    patterns.add_argument("--max-spacing-px", type=float)
    args = parser.parse_args(argv)
    if args.command == "reclassify-catalogue":
        import asyncio

        from osu_skill_lab.application.reclassification import reclassify_catalogue

        print(f"Created {asyncio.run(reclassify_catalogue())} catalogue snapshots")
        return 0
    source = Path(args.source)
    playback = NOMOD
    if args.command in {
        "inspect-visual",
        "inspect-segments",
        "inspect-gameplay",
        "inspect-official",
        "inspect-pattern-candidates",
    }:
        try:
            playback = PlaybackContext.from_names(args.mods, args.clock_rate)
        except ValueError as exc:
            parser.error(str(exc))
    if args.command == "inspect-official":
        from osu_skill_lab.official_cli import inspect_official_command

        return inspect_official_command(
            source,
            args.reference_dll,
            args.dotnet,
            playback,
            args.strains,
            args.perfect_score,
            args.score_json,
            args.store,
        )
    if args.command == "inspect-skills":
        if source.is_dir():
            parser.error("Expected one .osu file")
        return _inspect_osu(
            source,
            recursive=False,
            reference_dll=args.reference_dll,
            skills=True,
            compare_nine=args.compare_nine,
            skill_candidates=args.candidates,
        )
    if args.command == "inspect-tech":
        return _inspect_osu(
            source,
            recursive=args.recursive,
            reference_dll=args.reference_dll,
            tech=True,
            macro=args.macro,
        )
    if args.command == "inspect-pattern-candidates":
        return _inspect_osu(
            source,
            recursive=args.recursive,
            reference_dll=args.reference_dll,
            pattern_candidates=True,
            playback=playback,
        )
    if args.command == "inspect-visual":
        try:
            anchor_range = TimeRange(*args.range_ms) if args.range_ms is not None else None
        except ValueError as exc:
            visual.error(str(exc))
        return _inspect_osu(
            source,
            recursive=args.recursive,
            reference_dll=args.reference_dll,
            visual=True,
            anchor_range=anchor_range,
            summary_only=args.summary_only,
            playback=playback,
        )
    if args.command == "inspect-segments":
        try:
            segment_query = SegmentQuery(
                TimeRange(*args.range_ms) if args.range_ms is not None else None,
                args.window_ms,
                args.step_ms,
                args.load_half_life_ms,
            )
        except ValueError as exc:
            segments.error(str(exc))
        return _inspect_osu(
            source,
            recursive=args.recursive,
            reference_dll=args.reference_dll,
            segment_query=segment_query,
            segment_visual=args.include_visual,
            playback=playback,
        )
    if args.command == "inspect-gameplay":
        return _inspect_osu(
            source,
            recursive=args.recursive,
            reference_dll=args.reference_dll,
            gameplay=True,
            summary_only=args.summary_only,
            playback=playback,
        )
    if args.command == "inspect-circle-windows":
        return _inspect_osu(source, recursive=args.recursive, reference_dll=args.reference_dll)
    if args.command == "inspect-geometry":
        try:
            geometry_query = GeometryQuery(
                args.min_notes,
                args.min_rate,
                args.min_spacing_radii,
                args.min_wide_fraction,
                args.wide_spacing_radii,
            )
        except ValueError as exc:
            geometry.error(str(exc))
        return _inspect_osu(
            source,
            recursive=args.recursive,
            geometry_query=geometry_query,
            reference_dll=args.reference_dll,
        )
    if args.command in {"inspect-osu", "inspect-intervals"}:
        return _inspect_osu(
            source, recursive=args.recursive, intervals=args.command == "inspect-intervals"
        )
    if args.command == "inspect-patterns":
        try:
            query = SeriesQuery(
                args.min_notes, args.min_bpm, args.max_bpm, args.min_spacing_px, args.max_spacing_px
            )
        except ValueError as exc:
            patterns.error(str(exc))
        return _inspect_osu(source, recursive=args.recursive, query=query)
    return _extract_osz(source, Path(args.output_dir))


def _extract_osz(source: Path, output_dir: Path) -> int:
    try:
        sources = (
            sorted(
                (
                    path
                    for path in source.iterdir()
                    if path.is_file() and path.suffix.lower() == ".osz"
                ),
                key=lambda path: path.name.casefold(),
            )
            if source.is_dir()
            else [source]
        )
    except OSError:
        print("Cannot read source directory", file=sys.stderr)
        return 1
    if not sources:
        print("Source directory contains no .osz archives", file=sys.stderr)
        return 1
    failed = False
    for path in sources:
        try:
            result = extract_osz(path, output_dir)
        except (ArchiveError, OSError) as exc:
            print(json.dumps({"archive": path.name, "error": str(exc)}), file=sys.stderr)
            failed = True
            continue
        print(
            json.dumps(
                {
                    "archive": path.name,
                    "archive_sha256": result.archive_sha256,
                    "maps": len(result.beatmaps),
                    "output": str(result.directory),
                    "reused": result.reused,
                }
            )
        )
    return int(failed)


def _inspect_osu(
    source: Path,
    *,
    recursive: bool,
    query: SeriesQuery | None = None,
    intervals: bool = False,
    geometry_query: GeometryQuery | None = None,
    reference_dll: Path | None = None,
    gameplay: bool = False,
    summary_only: bool = False,
    segment_query: SegmentQuery | None = None,
    segment_visual: bool = False,
    visual: bool = False,
    anchor_range: TimeRange | None = None,
    playback: PlaybackContext = NOMOD,
    pattern_candidates: bool = False,
    skills: bool = False,
    compare_nine: bool = False,
    skill_candidates: bool = False,
    tech: bool = False,
    macro: bool = False,
) -> int:
    try:
        if source.is_dir():
            candidates = source.rglob("*") if recursive else source.iterdir()
            paths = sorted(
                (
                    path
                    for path in candidates
                    if path.is_file() and path.suffix.casefold() == ".osu"
                ),
                key=lambda path: str(path).casefold(),
            )
        else:
            paths = [source]
    except OSError:
        print("Cannot read source directory", file=sys.stderr)
        return 1
    if not paths:
        print("Source directory contains no .osu files", file=sys.stderr)
        return 1
    failed = False
    limits = ParserLimits()
    for path in paths:
        try:
            if path.suffix.casefold() != ".osu":
                raise BeatmapParseError("invalid_extension", "Expected an .osu file")
            with path.open("rb") as file:
                data = file.read(limits.max_file_bytes + 1)
            beatmap = parse_osu(data, limits=limits)
            if skills and reference_dll is not None:
                from osu_skill_lab.application.skill_profile import inspect_skills

                report = inspect_skills(
                    data, beatmap, reference_dll, compare_nine, experimental=skill_candidates
                )
            elif tech and reference_dll is not None:
                from osu_skill_lab.application.tech import inspect_tech

                report = asdict(inspect_tech(data, beatmap, reference_dll, macro=macro))
            elif pattern_candidates and reference_dll is not None:
                from osu_skill_lab.analysis.pattern_candidates import measure_pattern_candidates
                from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay

                report = asdict(
                    measure_pattern_candidates(
                        beatmap, inspect_gameplay(data, beatmap, reference_dll, playback)
                    )
                )
            elif visual and reference_dll is not None:
                from osu_skill_lab.infrastructure.reference_geometry import inspect_visual

                report = asdict(
                    inspect_visual(data, beatmap, reference_dll, anchor_range, playback)
                )
                if summary_only:
                    del report["heads"]
            elif segment_query is not None and reference_dll is not None:
                from osu_skill_lab.infrastructure.reference_geometry import inspect_segments

                report = asdict(
                    inspect_segments(
                        data,
                        beatmap,
                        reference_dll,
                        segment_query,
                        include_visual=segment_visual,
                        playback=playback,
                    )
                )
            elif gameplay and reference_dll is not None:
                from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay

                gameplay_report = inspect_gameplay(data, beatmap, reference_dll, playback)
                if summary_only:
                    report = {
                        field.name: getattr(gameplay_report, field.name)
                        for field in fields(gameplay_report)
                        if field.name not in {"transitions", "sliders", "summary"}
                    }
                    report["summary"] = asdict(gameplay_report.summary)
                else:
                    report = asdict(gameplay_report)
            elif reference_dll is not None and geometry_query is None:
                from osu_skill_lab.analysis.circle_windows import measure_circle_windows
                from osu_skill_lab.infrastructure.reference_geometry import (
                    PACKAGE_VERSION,
                    UPSTREAM_REVISION,
                    decode_reference_geometry,
                )

                effective = decode_reference_geometry(data, beatmap, reference_dll)
                report = asdict(
                    measure_circle_windows(
                        beatmap,
                        effective,
                        upstream_revision=UPSTREAM_REVISION,
                        package_version=PACKAGE_VERSION,
                    )
                )
            elif geometry_query is not None and reference_dll is not None:
                from osu_skill_lab.infrastructure.reference_geometry import inspect_geometry

                report = asdict(inspect_geometry(data, beatmap, reference_dll, geometry_query))
            elif intervals:
                report = asdict(inspect_intervals(beatmap))
            elif query is not None:
                report = asdict(inspect_patterns(beatmap, query))
            else:
                report = asdict(summarize_beatmap(beatmap))
            print(json.dumps({"file": str(path), **report}, allow_nan=False))
        except BeatmapParseError as exc:
            print(
                json.dumps(
                    {
                        "file": str(path),
                        "error": {
                            "code": exc.code,
                            "message": exc.message,
                            "section": exc.section,
                            "line_number": exc.line_number,
                        },
                    }
                ),
                file=sys.stderr,
            )
            failed = True
        except OSError as exc:
            print(json.dumps({"file": str(path), "error": str(exc)}), file=sys.stderr)
            failed = True
        except ValueError as exc:
            print(json.dumps({"file": str(path), "error": str(exc)}), file=sys.stderr)
            failed = True
    return int(failed)


def entrypoint() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    entrypoint()
