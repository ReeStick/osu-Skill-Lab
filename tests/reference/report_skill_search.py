"""Report weak positive checks and optionally evaluate independently reviewed maps."""

import argparse
import json
from pathlib import Path
from typing import Any

from tests.reference.evaluate_skill_search import TAG_NAMES
from tests.reference.skill_quality import ranking_metrics


def report(rows: list[dict[str, Any]], reviews: dict[str, dict[str, int]]) -> dict[str, Any]:
    result = {}
    for skill in (*TAG_NAMES, "spaced_burst", "slider_jump"):
        positive = {r["beatmap_id"] for r in rows if r["votes"].get(TAG_NAMES.get(skill), 0) >= 5}
        stats: dict[str, Any] = {"voted_positive": len(positive)}
        for rev in ("v2", "v3"):
            stats[rev + "_detected"] = sum(
                r["beatmap_id"] in positive and bool(r[rev]["counts"].get(skill)) for r in rows
            )
        ranks = {}
        for method in ("score", "coverage", "bpm", "sr"):
            available = (
                [r for r in rows if skill in r["v3"]["skills"]]
                if method in ("score", "coverage")
                else [r for r in rows if r.get(method) is not None]
            )
            ordered = sorted(
                available,
                key=lambda r: (
                    -(
                        r["v3"]["skills"][skill][method]
                        if method in ("score", "coverage")
                        else r[method]
                    ),
                    r["beatmap_id"],
                ),
            )
            ids = [r["beatmap_id"] for r in ordered]
            grades = {int(i): g for i, g in reviews.get(skill, {}).items()}
            metrics = (
                ranking_metrics(ids, grades)
                if grades.keys() == {r["beatmap_id"] for r in rows}
                else (None, None)
            )
            ranks[method] = {
                "returned": len(ids),
                "top10": ids[:10],
                "known_positive_in_top10": len(set(ids[:10]) & positive),
                "precision_at_10": metrics[0],
                "ndcg_at_10": metrics[1],
            }
        result[skill] = {**stats, "rankings": ranks}
    return result


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("jsonl", type=Path)
    p.add_argument("--manifests", nargs="+", required=True)
    p.add_argument("--grades", type=Path)
    a = p.parse_args()
    rows = [json.loads(line) for line in a.jsonl.read_text(encoding="utf-8-sig").splitlines()]
    selected = [r for r in rows if r["manifest"] in a.manifests]
    if not selected or len({r["beatmap_id"] for r in selected}) != len(selected):
        raise ValueError("Expected distinct selected difficulties")
    print(
        json.dumps(
            report(
                [r for r in selected if "v3" in r],
                json.loads(a.grades.read_text()) if a.grades else {},
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
