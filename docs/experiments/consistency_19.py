"""Audit the eight definition examples and timestamp choices. No tag prediction."""

import json
import sys
from pathlib import Path
from statistics import median

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from docs.experiments.tag_sets_17 import checked, fingerprints

ROOT = Path(".tools/lab-qa/consistency19")
OBSERVATIONS = "e5472281bcdfdc2e2f94f9a10550f90ebe9afd32de6c8717552381c204f1cb05"
PRIOR = "81433c8202073b1113c21fe41ef2c2fcdefe130c44e6e362e7308e9532d98b7f"
CURRENT = "a09affae8962daa1080e53c579145eaa12436f4fdd785c0fb917ec66ab2f3ca2"


def audit() -> None:
    rows = json.loads(checked(ROOT / "observations.json", OBSERVATIONS))
    keys = set(json.loads(checked(ROOT.parent / "tech18" / "assigned.json", PRIOR)))
    if len(rows) != 8:
        raise ValueError("Unexpected panel size")
    for row in rows:
        identity = fingerprints(row["sid"], row["mid"], row["md5"])
        if keys & identity:
            raise ValueError("Reused group or file")
        keys.update(identity)
        for method in ("global3", "thirds"):
            windows = sorted(row[method], key=lambda x: x["start"])
            if len(windows) != 3 or any(
                a["end"] >= b["start"] for a, b in zip(windows, windows[1:], strict=False)
            ):
                raise ValueError("Expected three disjoint excerpts")
    if sorted(keys) != json.loads(checked(ROOT / "assigned.json", CURRENT)):
        raise ValueError("Index differs from round 18 plus the eight examples")
    print("Excerpt selection | thirds covered | median combined difficulty share")
    for method in ("global3", "thirds"):
        count = sum(r["covered"] if method == "global3" else len(r[method]) for r in rows)
        mass = median(sum(w["share"] for w in r[method]) for r in rows)
        print(f"{method} | {count}/{3 * len(rows)} | {mass:.1%}")


if __name__ == "__main__":
    audit()
