"""Reproduce the public-map coverage audit; the manifest is a candidate list, not labels."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import httpx

from osu_skill_lab.analysis.features import extract_basic_features
from osu_skill_lab.analysis.map_skills import summarize
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.application.segment_preparation import prepare_segments


def audit(reference: Path, manifest: Path) -> None:
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for entry in entries:
            beatmap_id = entry["id"]
            try:
                response = client.get(f"https://osu.ppy.sh/osu/{beatmap_id}")
                response.raise_for_status()
                raw = response.content
                beatmap = parse_osu(raw)
                if entry.get("sha256") and entry["sha256"] != beatmap.source_sha256:
                    raise ValueError("revision_changed")
                total = extract_basic_features(beatmap).head_object_count
                snapshot = prepare_segments(raw, beatmap, reference)
                if snapshot.status != "complete":
                    raise ValueError(snapshot.error_code)
                skills = summarize(snapshot.candidates, total)
                examples = {
                    kind: asdict(
                        max(
                            (p for p in snapshot.candidates if p.candidate == kind),
                            key=lambda p: p.note_count,
                        )
                    )
                    for kind in {p.candidate for p in snapshot.candidates}
                }
                result = {
                    "id": beatmap_id,
                    "title": beatmap.metadata.title,
                    "sha256": beatmap.source_sha256,
                    "notes": total,
                    "skills": [asdict(s) for s in skills],
                    "examples": examples,
                }
            except (httpx.HTTPError, ValueError) as exc:
                result = {"id": beatmap_id, "error": str(exc)}
            print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    audit(args.reference, args.manifest)
