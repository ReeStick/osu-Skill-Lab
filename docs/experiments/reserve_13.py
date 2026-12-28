"""Reserve two candidate panels by metadata only. Never read a map or run a detector."""

import hashlib
import json
import random
from collections import defaultdict

from tag_search_11 import QA, load, sample, sources

RESERVE = QA / "blind-13.json"
SEED = 13281226


def reserve():
    manifest, _ = sources()
    old = load(
        QA / "measure10.jsonl",
        "94f6e5298f248b5afd796b2e519852044f66ea52146c0794f8c9b0c11fb6cd7c",
    )
    extra = load(
        QA / "packs11.jsonl",
        "293b97a122b3fd235f56574c9aa15607de660523edc567506fa44e4597654831",
    )
    # The extra SR-matched controls from study 11 are not all in the two files.
    seen = {r["sha256"] for r in old + extra}
    seen.update(r["sha256"] for _, x, y in sample(old) for r in (x, y))
    prior = [r for r in manifest if r["sha256"] in seen]
    if len(prior) != len(seen):
        raise ValueError("Incomplete history")
    excluded = {r["mapset_group"] for r in prior}
    used_ids = {r["claimed_beatmap_id"] for r in prior}
    used_sets = {r["claimed_beatmap_set_id"] for r in prior}
    groups = defaultdict(list)
    for r in manifest:
        group = r["mapset_group"]
        bid, sid = r["claimed_beatmap_id"], r["claimed_beatmap_set_id"]
        if group in excluded or bid in used_ids or sid in used_sets:
            continue
        if (bid or 0) > 0 and (sid or 0) > 0 and str(sid) == group:
            groups[group].append(r)

    # Choose one file per group before matching adjacent SR ranks.
    rng = random.Random(SEED)
    rows = [rng.choice(groups[g]) for g in sorted(groups)]
    rows.sort(key=lambda r: r["star_rating"])
    if not rows or len(rows) % 2:
        raise ValueError("Expected complete SR pairs")
    for key in ("sha256", "claimed_beatmap_id", "mapset_group"):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError(f"Duplicate {key}")
    panels = {"test": {}, "validation": {}}
    for i in range(0, len(rows), 2):
        pair = rows[i : i + 2]
        rng.shuffle(pair)
        for panel, row in zip(panels.values(), pair, strict=True):
            panel[row["mapset_group"]] = row["sha256"]
    return panels


if __name__ == "__main__":
    panels = reserve()
    payload = json.dumps(panels, sort_keys=True, separators=(",", ":")).encode()
    if RESERVE.exists():
        if RESERVE.read_bytes() != payload:
            raise ValueError("Refusing to replace the existing reservation")
    else:
        with RESERVE.open("xb") as file:
            file.write(payload)
    print({name: len(panel) for name, panel in panels.items()}, hashlib.sha256(payload).hexdigest())
