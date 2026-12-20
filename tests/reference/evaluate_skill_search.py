"""Evaluate the frozen public manifests without writing beatmap files."""

import argparse
import json
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx

from osu_skill_lab.analysis.parser import BeatmapParseError, parse_osu
from osu_skill_lab.analysis.skill_ranking import summarize_skills
from osu_skill_lab.application.segment_preparation import prepare_segments
from tests.reference.probe_public_examples import fetch_pinned_map

TAG_NAMES = {
    "jump": "skillset/jumps",
    "stream": "skillset/streams",
    "burst": "streams/bursts",
    "spaced_stream": "streams/spaced streams",
    "cutstream": "streams/cutstreams",
    "linear_jump": "jumps/linear",
}


def evaluate(example: dict[str, Any], reference: Path, client: httpx.Client) -> dict[str, Any]:
    data = fetch_pinned_map(client, example["beatmap_id"], example["sha256"])
    try:
        beatmap = parse_osu(data)
    except BeatmapParseError as exc:
        return {"error": exc.code}
    output: dict[str, Any] = {}
    anchor_checks = {
        5600010: [("burst", 226557), ("jump", 227952)],
        2079597: [("stream", 103062), ("stream", 189332), ("jump", 129170)],
        1860169: [("stream", 288321), ("stream", 390223)],
        4859465: [("burst", 46949)],
        5054932: [("jump", 453668), ("jump", 457493)],
    }
    output["bpm"] = example.get("website_bpm")
    output["sr"] = example.get("website_sr")
    output["votes"] = example.get("top_tag_votes", {})
    for legacy, name in [(True, "v2"), (False, "v3")]:
        snapshot = prepare_segments(data, beatmap, reference, legacy)
        if snapshot.status != "complete":
            return {"error": snapshot.error_code}
        output[name] = {
            "identity": snapshot.identity_sha256,
            "counts": dict(Counter(p.candidate for p in snapshot.candidates)),
            "skills": {
                s.skill: {
                    **asdict(s),
                    "evidence_ms": [
                        snapshot.candidates[s.evidence_ordinal].start_ms,
                        snapshot.candidates[s.evidence_ordinal].end_ms,
                    ],
                }
                for s in summarize_skills(snapshot)
            },
        }
        output[name]["source_points"] = [
            [
                kind,
                ms,
                any(
                    p.candidate == kind and p.start_ms <= ms <= p.end_ms
                    for p in snapshot.candidates
                ),
            ]
            for kind, ms in anchor_checks.get(example["beatmap_id"], [])
        ]
        anchor = example.get("anchor_ms")
        if anchor is not None:
            output[name]["anchor_hit"] = any(
                p.candidate == example["target"]
                and max(0, p.start_ms - anchor, anchor - p.end_ms) <= example["anchor_tolerance_ms"]
                for p in snapshot.candidates
            )
    return output


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("reference", type=Path)
    args.add_argument("manifests", type=Path, nargs="+")
    options = args.parse_args()
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for path in options.manifests:
            for example in json.loads(path.read_text(encoding="utf-8"))["examples"]:
                row = {"beatmap_id": example["beatmap_id"], "manifest": path.name}
                try:
                    row.update(evaluate(example, options.reference, client))
                except (ValueError, OSError, httpx.HTTPError) as exc:
                    row["error"] = str(exc)
                print(json.dumps(row, allow_nan=False), flush=True)
                time.sleep(0.6)


if __name__ == "__main__":
    main()
