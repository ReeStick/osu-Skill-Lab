"""Audit one external Tech review. The optional JSON is the Blind.html export."""

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from docs.experiments.tag_search_11 import CORPUS, QA, load
from tests.reference.skill_quality import recommendation_metrics

ROOT = QA / "tech15"
SEED = 4279613916
PREDICTIONS = "2e818fcbe07e547ed5b5a6cf9de49c6c4cb4d7de36a98820e28d057b4bebd9b8"
FIELDS = ("sid", "mid", "artist", "title", "diff", "mapper", "stars", "length")


def audit():
    draw = load(
        ROOT / "draw.json",
        "4154df9c78b5f583ffae45672d4a1377e47887fba9ed61cedff3460ca9d721c6",
    )
    packs = load(
        ROOT / "labels.jsonl",
        "994c4612f274df6f396e6bd67fa46a166322149b53bb0cfe905a22ce4d4aa81b",
    )
    local = load(
        CORPUS / "manifest.jsonl",
        "2ec3ce106aa26f587e478cd0f4234dd1b1f4ba14d31885c3d0fd2a0a3030ac1b",
    )
    sets = {r["claimed_beatmap_set_id"] for r in local}
    ids = {r["claimed_beatmap_id"] for r in local}
    hashes = {r["sha256"] for r in local}
    for pack in packs:
        sets.update(pack["sid"])
        ids.update(pack["mid"])

    # Replay the set shuffle, then pick a single difficulty without looking at predictions.
    rng = random.Random(SEED)
    ordered = sorted(draw, key=lambda x: x["sid"])
    rng.shuffle(ordered)
    log = load(ROOT / "predictions.jsonl", PREDICTIONS)
    if ordered != draw or len({s["sid"] for s in draw}) != len(draw):
        raise ValueError("Unexpected draw or duplicate mapset")
    for s, row in zip(draw, log, strict=True):
        choice = rng.choice(sorted(s["maps"], key=lambda x: x["mid"]))
        if (
            choice != s["map"]
            or s["sid"] != row["sid"]
            or choice["mid"] != row["mid"]
            or s["tag"]
            or s["sid"] in sets
            or ids.intersection(s["ids"])
        ):
            raise ValueError("Unexpected selection or overlap")
        if "skip" in row:
            continue
        if (
            row["sha"] in hashes
            or row["md5"] != choice["md5"]
            or row["stars"] <= 5
            or (row["slider"] and not row["tech"])
        ):
            raise ValueError("Unexpected input, checksum or tag relationship")
    rows = [r for r in log if "skip" not in r]
    for key in ("mid", "sha", "md5", "identity"):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError(f"Duplicate {key}")
    print("Mapsets", len(draw), "eligible", len(rows), "packs", len(packs))
    print("Exclusions", dict(Counter(r["skip"] for r in log if "skip" in r)))
    # The review cap was chosen from eligibility counts without inspecting predictions.
    rows = rows[:80]
    print("Selected", len(rows))
    random.Random(SEED + 15).shuffle(rows)
    public = [{k: r[k] for k in FIELDS} for r in rows]
    survey = hashlib.sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()[:16]
    print("Survey", survey)
    return survey, rows


def score(survey, rows, export, *, partial=False):
    if export["version"] != 15 or export["id"] != survey:
        raise ValueError("Wrong questionnaire")
    answers = {r["mid"]: r for r in export["answers"]}
    if len(answers) != len(export["answers"]) or len(answers) != len(rows):
        raise ValueError("Duplicate or missing answers")
    for row in rows:
        a = answers.get(row["mid"])
        if not a or a["sid"] != row["sid"]:
            raise ValueError("Wrong mapset or difficulty")
        if any(a[k] not in ("yes", "no", "unsure", None) for k in ("tech", "slider")):
            raise ValueError("Unknown rating")
    incomplete = sum(a["tech"] is None or a["slider"] is None for a in answers.values())
    if incomplete and not partial:
        raise ValueError("Unfinished survey. Use --partial to score only explicit answers.")
    if incomplete:
        print("Partial review | incomplete maps", incomplete, "of", len(rows))
    print("Tag | n | precision recall F1 F0.5 | FP FN")
    scores = []
    for key, name in (("tech", "Tech"), ("slider", "Slider Tech")):
        pairs = [
            (answers[r["mid"]][key] == "yes", r[key])
            for r in rows
            if answers[r["mid"]][key] in ("yes", "no")
        ]
        metrics = recommendation_metrics(pairs)
        display = " ".join(f"{m:.1%}" if m is not None else "—" for m in metrics)
        print(name, len(pairs), display, pairs.count((False, True)), pairs.count((True, False)))
        if {y for y, _ in pairs} == {True, False}:
            scores.append(metrics.f05)
    print("Macro-F0.5", f"{mean(scores):.1%}" if len(scores) == 2 else "—")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answers", nargs="?", type=Path)
    parser.add_argument(
        "--partial", action="store_true", help="Allow blank ratings, excluding them per tag"
    )
    args = parser.parse_args()
    survey, rows = audit()
    if args.answers:
        score(survey, rows, json.loads(args.answers.read_bytes()), partial=args.partial)
