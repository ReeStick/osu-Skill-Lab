"""Compare frozen v1/v2 candidates and public references without saving maps."""

import argparse
import json
import time
from collections import Counter
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path
from statistics import median

import httpx

from osu_skill_lab.analysis.circle_windows import measure_circle_windows
from osu_skill_lab.analysis.gameplay import GameplayReport
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.pattern_candidates import PatternSpan, measure_pattern_candidates
from osu_skill_lab.infrastructure.official_engine import calculate_official
from osu_skill_lab.infrastructure.reference_geometry import (
    PACKAGE_VERSION,
    UPSTREAM_REVISION,
    decode_reference_geometry,
    inspect_gameplay,
)
from tests.reference.probe_public_examples import fetch_pinned_map


def _anchor_distance(span: PatternSpan, ms: float) -> float:
    return max(0, span.start_ms - ms, ms - span.end_ms)


def _mixed_sequences(spans: tuple[PatternSpan, ...], report: GameplayReport) -> dict[str, object]:
    """Describe consecutive v2 slider-jump pairs containing circles and sliders."""
    groups: list[list[PatternSpan]] = []
    for span in spans:
        if span.candidate != "slider_jump":
            continue
        if groups and groups[-1][-1].end_index == span.start_index:
            groups[-1].append(span)
        else:
            groups.append([span])
    count = 0
    longest_length = 0
    longest: dict[str, object] | None = None
    for group in groups:
        if len(group) < 2:
            continue
        rows = report.transitions[group[0].start_index : group[-1].end_index]
        kinds = [rows[0].from_kind, *(t.to_kind for t in rows)]
        if "circle" not in kinds or "slider" not in kinds:
            continue
        count += 1
        if len(kinds) > longest_length:
            longest_length = len(kinds)
            longest = {
                "start_ms": group[0].start_ms,
                "end_ms": group[-1].end_ms,
                "kinds": kinds,
                "tail_gaps_ms": [t.tail_gap_ms for t in rows],
                "tail_spacings_radii": [t.tail_spacing_radii for t in rows],
            }
    return {"count": count, "longest": longest}


def _linear_diagnostics(report: GameplayReport) -> dict[str, object]:
    circles = [
        t
        for t in report.transitions
        if t.from_kind == t.to_kind == "circle"
        and t.head_spacing_radii is not None
        and t.onset_interval_ms > 0
    ]
    counts: Counter[str] = Counter()
    for previous, current in pairwise(circles):
        angle = current.signed_circle_turn_deg
        a = previous.head_spacing_radii
        b = current.head_spacing_radii
        if current.target_index != previous.target_index + 1 or angle is None:
            continue
        if a is None or b is None:
            continue
        if abs(angle) <= 30:
            kind = "forward"
        elif abs(angle) >= 150:
            kind = "reverse"
        else:
            continue
        counts[kind] += 1
        if min(a, b) >= 5:
            counts[f"{kind}_wide"] += 1
            if 2000 / (previous.onset_interval_ms + current.onset_interval_ms) >= 5:
                counts[f"{kind}_wide_fast"] += 1
    return {
        "circle_transitions": len(circles),
        "median_interval_ms": median([t.onset_interval_ms for t in circles]) if circles else None,
        "counts": dict(counts),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("reference_dll", type=Path)
    parser.add_argument("--current-dll", type=Path)
    parser.add_argument("--dotnet", default="dotnet")
    args = parser.parse_args()
    examples = json.loads(args.manifest.read_text(encoding="utf-8"))["examples"]
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for example in examples:
            bid = example["beatmap_id"]
            row: dict[str, object] = {"beatmap_id": bid}
            try:
                data = fetch_pinned_map(client, bid, example["sha256"])
                beatmap = parse_osu(data)
                effective = decode_reference_geometry(data, beatmap, args.reference_dll)
                v1 = measure_circle_windows(
                    beatmap,
                    effective,
                    upstream_revision=UPSTREAM_REVISION,
                    package_version=PACKAGE_VERSION,
                )
                gameplay = inspect_gameplay(data, beatmap, args.reference_dll)
                v2 = measure_pattern_candidates(beatmap, gameplay)
                target = {
                    "skillset/jumps": "jump",
                    "skillset/streams": "stream",
                    "streams/spaced streams": "spaced_stream",
                }.get(example.get("target"), example.get("target"))
                candidates = [s for s in v2.spans if s.candidate == target]
                anchor = example.get("anchor_ms")
                if anchor is not None:
                    exemplar = min(
                        candidates, key=lambda s: _anchor_distance(s, anchor), default=None
                    )
                    row.update(
                        anchor_ms=anchor,
                        anchor_matched=any(
                            _anchor_distance(s, anchor) <= example["anchor_tolerance_ms"]
                            for s in candidates
                        ),
                        closest_anchor_distance_ms=_anchor_distance(exemplar, anchor)
                        if exemplar
                        else None,
                        anchor_transitions=[
                            {
                                "start_ms": t.start_ms,
                                "end_ms": t.end_ms,
                                "from_kind": t.from_kind,
                                "to_kind": t.to_kind,
                                "interval_ms": t.onset_interval_ms,
                                "head_spacing": t.head_spacing_radii,
                                "tail_spacing": t.tail_spacing_radii,
                                "tail_gap": t.tail_gap_ms,
                                "turn": t.signed_circle_turn_deg,
                            }
                            for t in gameplay.transitions
                            if abs(t.end_ms - anchor) <= 500
                        ],
                    )
                else:
                    exemplar = max(candidates, key=lambda s: s.note_count, default=None)
                row.update(
                    target=target,
                    v1=dict(Counter(s.candidate for s in v1.spans)),
                    v2=dict(Counter(s.candidate for s in v2.spans)),
                    target_found=bool(candidates),
                    exemplar=asdict(exemplar) if exemplar else None,
                    mixed_slider_jump_runs=_mixed_sequences(v2.spans, gameplay),
                    linear_diagnostics=_linear_diagnostics(gameplay),
                    coverage=[
                        v2.examined_circle_transitions,
                        v2.eligible_circle_transitions,
                        v2.examined_slider_transitions,
                        v2.eligible_slider_transitions,
                    ],
                )
                if args.current_dll is not None:
                    official = calculate_official(
                        data, beatmap, args.current_dll, dotnet=args.dotnet, include_strains=True
                    )
                    row["current_difficulty"] = (
                        asdict(official.difficulty.values) if official.difficulty.values else None
                    )
                    if exemplar is not None and official.strains is not None:
                        applicable = [
                            s
                            for s in official.strains
                            if exemplar.start_index < s.target_index <= exemplar.end_index
                        ]
                        if applicable:
                            row["local_strain_peaks"] = {
                                name: max(getattr(s, name) for s in applicable)
                                for name in ("aim", "speed", "reading")
                            }
            except (OSError, ValueError, httpx.HTTPError) as exc:
                row["error"] = str(exc)
            print(json.dumps(row, allow_nan=False), flush=True)
            time.sleep(0.5)


if __name__ == "__main__":
    main()
