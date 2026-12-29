"""Offline search study. Run from repository root with the local QA snapshots."""

import argparse
import hashlib
import json
import os
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import ceil
from pathlib import Path
from statistics import median

from osu_skill_lab.analysis.map_skills import KINDS, select_leaders, summarize
from osu_skill_lab.analysis.models import Spinner
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.skill_difficulty import (
    _performance_mass,
    attribute_difficulty,
    weighted_peaks,
)
from osu_skill_lab.analysis.skill_patterns import catalogue_patterns
from osu_skill_lab.infrastructure.difficulty_engine import (
    calculate_difficulty,
    calculate_strain_profile,
)
from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay

QA = Path(".tools/lab-qa")
CORPUS = Path("data/unpacked_osu_maps/local-songs-gt5")
DLL = Path(
    os.environ.get(
        "OSU_REFERENCE_DLL",
        ".tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll",
    )
)
ALT, SPEED = "aTurn", "speed14"


def load(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected snapshot: {path.name}")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in raw.splitlines()]
    return json.loads(raw)


def sources():
    manifest = load(
        CORPUS / "manifest.jsonl",
        "2ec3ce106aa26f587e478cd0f4234dd1b1f4ba14d31885c3d0fd2a0a3030ac1b",
    )
    matches = load(
        QA / "ocmatch.json", "b7b587d332046cad165b1d67058a17984c451d538f920225ed767e8eb738ab83"
    )
    return manifest, {j: m for j, m in matches.items() if m["fav"] > 0}


def sample(previous):
    manifest, matches = sources()
    used = {r["mapset_group"] for r in previous}
    counts = Counter(r["claimed_beatmap_id"] for r in manifest)
    pool = [
        r
        for r in manifest
        if r["mapset_group"] not in used
        and (r["claimed_beatmap_id"] or 0) > 0
        and counts[r["claimed_beatmap_id"]] == 1
    ]
    random.Random(11281226).shuffle(pool)
    pairs = []
    for key, limit in [(SPEED, 15), (ALT, 60)]:
        ids = {i for m in matches.values() if m["key"] == key for i in m["matched"]}
        positive = {r["mapset_group"] for r in manifest if r["claimed_beatmap_id"] in ids}
        controls = [r for r in pool if r["mapset_group"] not in positive]
        for x in pool:
            if x["mapset_group"] in used or x["claimed_beatmap_id"] not in ids:
                continue
            y = min(
                (r for r in controls if r["mapset_group"] not in used),
                key=lambda r: abs(x["star_rating"] - r["star_rating"]),
            )
            if abs(x["star_rating"] - y["star_rating"]) > 0.02:
                continue
            used.update([x["mapset_group"], y["mapset_group"]])
            pairs.append((key, x, y))
            limit -= 1
            if not limit:
                break
    assert len(used) == len(previous) + 2 * len(pairs)
    return pairs


def weights(raw, bm):
    """Replicate study 10 target weights, checked on its 80 matched pairs."""
    profile = calculate_strain_profile(raw, bm, calculate_difficulty(raw, bm))
    times = [o.start_time_ms for o in bm.hit_objects]
    weights = [0.0] * len(times)
    sections = [[] for _ in profile.aim]
    start = ceil(times[1] / 400)
    for i, t in enumerate(times[1:], 1):
        sections[ceil(t / 400) - start].append(i)
    for peaks, rating, count in [
        (profile.aim, profile.aim_rating, 10),
        (profile.speed, profile.speed_rating, 5),
    ]:
        component = weighted_peaks(peaks, count)
        scale = _performance_mass(rating) / (sum(component) or 1)
        last = 1
        for section, mass in zip(sections, component, strict=True):
            heads = section or [last]
            last = heads[-1]
            for i in heads:
                weights[i] += mass * scale / len(heads)
    total = sum(weights)
    return [w / total for w in weights]


def measure(row):
    raw = (CORPUS / row["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == row["sha256"]
    bm = parse_osu(raw)
    ts = inspect_gameplay(raw, bm, DLL).transitions
    w = weights(raw, bm)
    n = sum(not isinstance(o, Spinner) for o in bm.hit_objects)
    sr = row["star_rating"]
    limit = 12 + 0.4 * min(1, max(0, sr - 5.5)) + 2.4 * min(1, max(0, sr - 7.5))
    rates = {"speed14": 14, "speed12": 12, "fixed": 12.4, "relativeSpeed": limit}
    variants = ["aShape", "turn60", "wide45", "noAngle", "tempo"]
    hits = {key: set() for key in [ALT, *variants, *rates]}
    for i in range(len(ts) - 3):
        z = ts[i : i + 7]
        dt = [t.onset_interval_ms if "spinner" not in (t.from_kind, t.to_kind) else 0 for t in z]
        if min(dt[:4]) <= 0:
            continue
        for k, f in rates.items():
            if f * sum(dt[:4]) <= 4000 and sum(f * t <= 1000 for t in dt[:4]) >= 3:
                hits[k].update(range(i + 1, i + 5))
        if len(z) < 7 or min(dt) <= 0 or 210000 / sum(dt) < 260:
            continue
        heads = range(i + 1, i + 8)
        d = median((t.head_spacing_radii or 0) / 2 for t in z)
        angles = [abs(t.signed_circle_turn_deg or 0) for t in z[1:]]
        if (
            2 <= d <= 4
            and median(angles) >= 60
            and max(abs(t / median(dt) - 1) for t in dt) <= 0.05
        ):
            hits[ALT].update(heads)
        if 210000 / sum(dt) >= 360 or max(dt) / min(dt) > 1.10:
            continue
        hits["tempo"].update(heads)
        if not 0.5 <= d <= 4:
            continue
        hits["noAngle"].update(heads)
        turns = [
            abs(t.signed_circle_turn_deg) for t in z[1:] if t.signed_circle_turn_deg is not None
        ]
        if len(turns) >= 3 and median(turns) >= 45:
            hits["aShape"].update(heads)
            if median(turns) >= 60:
                hits["turn60"].update(heads)
            if d >= 2:
                hits["wide45"].update(heads)
    for key in variants:
        hits[key].update(hits[ALT])
    result = {}
    for key, targets in hits.items():
        d = sum(w[i] for i in sorted(targets))
        notes = len(targets | {i - 1 for i in targets}) / n
        if "skills" in row and key in (ALT, "aShape", SPEED, "speed12", "relativeSpeed"):
            ref = row["skills"].get(key, [0, 0])
            assert abs(d - ref[0]) < 1e-8 and abs(notes - ref[1]) < 1e-8
        result[key] = (d, notes)
    return result


def compare(rows):
    for k in (ALT, SPEED):
        for band in ("all", "<7", ">=7"):
            sample = [
                (x, y)
                for key, x, y in rows
                if key == k and (band == "all" or (x["star_rating"] < 7) == (band == "<7"))
            ]
            if not sample:
                continue
            print(
                k,
                band,
                len(sample),
                "max SR gap",
                max(abs(x["star_rating"] - y["star_rating"]) for x, y in sample),
            )
            for variant in (
                [ALT, "tempo", "noAngle", "turn60", "wide45", "aShape", "aShapeN"]
                if k == ALT
                else [SPEED, "speed12", "bridge12", "fixed", "relativeSpeed"]
            ):

                def score(row, v=variant):
                    m = row["measurement"]
                    if v == "aShapeN":
                        return m["aShape"][1]
                    if v in ("bridge12", "fixed", "relativeSpeed"):
                        return max(m[SPEED][0], m["speed12" if v == "bridge12" else v][0] / 2)
                    return m[v][0]

                z = [(score(x), score(y)) for x, y in sample]
                print(
                    variant,
                    sum(a >= 0.1 for a, b in z),
                    sum(b >= 0.1 for a, b in z),
                    "wins/losses",
                    sum(a > b + 1e-10 for a, b in z),
                    sum(b > a + 1e-10 for a, b in z),
                )


def run_pairs(old):
    control = [
        (k, x, y)
        for k in (ALT, SPEED)
        for x in old
        if x.get("expected") == k and x.get("role") == "collection"
        for y in old
        if y.get("pair") == x["pair"] and y.get("role") == "background"
    ]
    assert len(control) == 80
    fresh = sample(old)
    rows = [r for _, x, y in control + fresh for r in (x, y)]
    print(
        "Split",
        Counter(k for k, x, y in fresh),
        hashlib.sha256("".join(r["sha256"] for r in rows).encode()).hexdigest(),
        flush=True,
    )
    with ProcessPoolExecutor(4) as pool:
        for r, values in zip(rows, pool.map(measure, rows), strict=True):
            r["measurement"] = values
    compare(control)
    compare(fresh)


def catalogue():
    specs = load(
        QA / "v6-catalogue-inputs.json",
        "d9882198247612efda40e861d4d5d52e1d08cb10ab5e45cb9d550093275b81f5",
    )
    replay = load(
        QA / "v9-replay-results.jsonl",
        "64a72b8552ee953e63a0f9c20205e59889c5fc2a2d4968dcf7112f07bfcdc4b7",
    )
    assert len(specs) == len(replay) == len({r["id"] for r in replay}) == 387
    rows = []
    for r in replay:
        spec = specs[r["id"]]
        if not (spec["verified"] or spec["source"]):
            continue
        main = set(r["tags"])
        assert r["status"] == "complete" and main == select_leaders(r["scores"], 0.1, 0.1)
        independent = select_leaders(r["scores"], 0.1, 1)
        assert independent == {k for k, v in r["scores"].items() if v >= 0.1}
        guarded = main | {k for k in independent if r["coverage"][k] >= 0.1}
        volume = {k for k in r["scores"] if max(r["scores"][k], r["coverage"][k]) >= 0.1}
        stream = main | (independent & {"stream"})
        practice = main.copy()
        if r["scores"].get("stream", 0) >= 0.05 and r["coverage"]["stream"] >= 0.1:
            practice.add("stream")
        rows.append(
            dict(r, sr=spec["sr"], A=main, B=independent, C=guarded, V=volume, S=stream, E=practice)
        )
    empty = [r for r in rows if not r["A"]]
    print(
        "Public, empty, no spans, empty <5",
        len(rows),
        len(empty),
        sum(not r["scores"] for r in empty),
        sum(r["sr"] < 5 for r in empty),
    )
    for mode in "ABCVSE":
        print(
            mode,
            "tags, changed maps",
            sum(len(r[mode]) for r in rows),
            sum(r["A"] != r[mode] for r in rows),
            "empty",
            sum(not r[mode] for r in rows),
            Counter(k for r in rows for k in r[mode]),
        )
        for band in [None, 5, 6, 7, 8]:
            pool = [r for r in rows if band is None or int(r["sr"]) == band]
            changes = {}
            for k in KINDS:
                ranked = sorted(pool, key=lambda r, key=k: (-r["scores"].get(key, 0), int(r["id"])))
                before, after = [[r["id"] for r in ranked if k in r[m]][:10] for m in ("A", mode)]
                if before != after:
                    changes[k] = (len(before), len(after), len(set(after) - set(before)))
            print("Top 10", band, changes)


def scores(row, tag):
    skills = row["skills"]

    def share(k):
        return skills.get(k, [0.0])[0]

    d, n, p = skills.get(tag, [0.0, 0.0, 0.0])[:3]
    variants = {
        "jump": d,
        "stream": 0.4 * d + 0.45 * n + 0.15 * p,
        "spaced_stream": d,
        "death": d,
        "cutstream": d * (2 if row["ne"] >= 2 else 1),
        "scaled": max(d, share("bPair") / 1.5),
        SPEED: max(d, share("relativeSpeed") / 2),
        ALT: share("aShape"),
    }
    test = variants[tag]
    result = dict(base=d, trial=test, volume=max(d, n))
    if tag == "scaled":
        result.update(equal=max(d, share("bSame") / 1.5), short=share("burst"))
    if tag == SPEED:
        result.update(fixed12=max(d, share("speed12") / 2), only12=share("speed12"))
    if tag == "death":
        result.update(longer=share("death48"))
    if tag == ALT:
        narrow = share("aNarrow")
        result.update(
            narrow=narrow,
            extended=max(test, narrow if narrow and skills["aNarrow"][4] >= 12 else 0),
        )
    if tag == "stream":
        result.update(either=max(d, test), guarded=max(d, min(n, 2 * d)))
    return result


def replay_map(r):
    raw = (CORPUS / r["file"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == r["sha256"]
    bm = parse_osu(raw)
    spans = catalogue_patterns(bm, inspect_gameplay(raw, bm, DLL)).spans
    profile = calculate_strain_profile(raw, bm, calculate_difficulty(raw, bm))
    _, shares = attribute_difficulty(tuple(o.start_time_ms for o in bm.hit_objects), spans, profile)
    n = sum(not isinstance(o, Spinner) for o in bm.hit_objects)
    return dict(
        sha=r["sha256"],
        scores={s.skill: s.difficulty_share for s in shares},
        coverage={s.skill: s.coverage for s in summarize(spans, n)},
    )


def replay_packs(inputs, by_tag, panel, focused):
    with ProcessPoolExecutor(5) as pool:
        rows = {r["sha"]: r for r in pool.map(replay_map, inputs)}
    groups = []
    for k, ids in by_tag.items():
        if k in KINDS:
            groups += [("label", k, ids), ("unlabelled240", k, panel - ids)]
    groups.append(("focused", "stream", focused))
    for name, k, ids in groups:
        totals = Counter()
        for sha in ids:
            scores = rows[sha]["scores"]
            main = k in select_leaders(scores, 0.1, 0.1)
            d, n = scores.get(k, 0), rows[sha]["coverage"].get(k, 0)
            totals.update(
                dict(
                    A=main,
                    B=d >= 0.1,
                    C=main or (d >= 0.1 and n >= 0.1),
                    E=main or (k == "stream" and d >= 0.05 and n >= 0.1),
                    volume=max(d, n) >= 0.1,
                    missing=k not in scores,
                )
            )
        print("v9", name, k, len(ids), totals)


def confirmed_example(key, sha, row, meta, sources):
    """Keep the external label, the two predictions and the local witness separate."""
    test = scores(row, key)
    alternatives = {SPEED: "relativeSpeed", ALT: "aShape", "scaled": "bPair"}
    branch = alternatives.get(key, key)
    if key in (SPEED, "scaled") and (test["base"] >= 0.1 or branch not in row["skills"]):
        branch = key
    witness = row["skills"].get(branch)
    return {
        "sha256": sha,
        "beatmap_id": meta["claimed_beatmap_id"],
        "mapset_group": meta["mapset_group"],
        "star_rating": meta["star_rating"],
        "tag": {ALT: "alternate", SPEED: "speed", "scaled": "burst", "death": "deathstream"}.get(
            key, key
        ),
        "positive_sources": sources,
        "skills09": test["base"] >= 0.1,
        "trial": test["trial"] >= 0.1,
        "trial_branch": branch,
        "trial_example_ms_heads": witness[3] if witness else None,
        "trial_branch_dnp": witness[:3] if witness else None,
    }


def packs(previous, replay=False, export=None):
    manifest, matches = sources()
    # ocmatch.py selected the last manifest row per ID BEFORE checking MD5 and SHA.
    by_id = {r["claimed_beatmap_id"]: r for r in manifest}
    more = load(
        QA / "packs11.jsonl", "293b97a122b3fd235f56574c9aa15607de660523edc567506fa44e4597654831"
    )
    data = {x["sha256"]: x for x in previous + more}
    assert len(data) == len(previous) + len(more)
    labels = {j: {by_id[i]["sha256"] for i in m["matched"]} for j, m in matches.items()}
    all_files = set.union(*labels.values())
    base = {r["sha256"]: r for r in manifest if r["sha256"] in all_files}
    assert all_files <= data.keys()
    for sha, r in base.items():
        assert hashlib.sha256((CORPUS / r["file"]).read_bytes()).hexdigest() == sha
    print(
        "Packs, files, groups",
        len(labels),
        len(base),
        len({r["mapset_group"] for r in base.values()}),
    )
    counts = Counter()
    by_tag = {}
    examples = []
    old_groups = {r["mapset_group"] for r in previous}
    for k in ("jump", "stream", "spaced_stream", "cutstream", "death", "scaled", SPEED, ALT):
        sets = {j: v for j, v in labels.items() if matches[j]["key"] == k}
        positives = set.union(*sets.values())
        by_tag["burst" if k == "scaled" else k] = positives
        counts.update(positives)
        other = {r["sha256"] for r in previous if "expected" not in r} - positives
        new = {s for s in positives if base[s]["mapset_group"] not in old_groups}
        for s in sorted(positives):
            origins = [
                {"id": int(j), "favourites": matches[j]["fav"]} for j, v in sets.items() if s in v
            ]
            examples.append(confirmed_example(k, s, data[s], base[s], origins))
        extra = {}
        if k == "stream":
            extra["focused"] = sets["388"] | sets["1910"]
            extra["gym_only"] = sets["16393"] - extra["focused"]
        if k == ALT:
            extra["full_name"] = positives.intersection(sets["1226"] | sets["3925"] | sets["4052"])
        for name, ids in {
            "all": positives,
            "new": new,
            "unlabelled240": other,
            **extra,
            **sets,
        }.items():
            if not ids:
                continue
            results = [scores(data[i], k) for i in ids]
            totals = {v: sum(r[v] >= 0.1 for r in results) for v in results[0]}
            missing = sum(k not in data[i]["skills"] for i in ids)
            lost = sum(r["base"] >= 0.1 > r["trial"] for r in results)
            print(k, name, len(ids), "absent", missing, "lost", lost, totals)
        groups = Counter(base[s]["mapset_group"] for s in positives)
        print(
            "Equal mapset weight",
            len(groups),
            {
                v: round(
                    100
                    * sum(
                        (scores(data[s], k)[v] >= 0.1) / groups[base[s]["mapset_group"]]
                        for s in positives
                    )
                    / len(groups),
                    1,
                )
                for v in ("base", "trial")
            },
        )
    print("Labels per file", Counter(counts.values()), "total", sum(counts.values()))
    assert len({(r["sha256"], r["tag"]) for r in examples}) == sum(counts.values())
    assert all(r["positive_sources"] for r in examples)
    assert all(not r["trial"] or r["trial_example_ms_heads"][2] >= 5 for r in examples)
    print("Hits by rule", {k: sum(r[k] for r in examples) for k in ("skills09", "trial")})
    print("No trial span", Counter(r["tag"] for r in examples if not r["trial_example_ms_heads"]))
    if export:
        with export.open("x", encoding="utf-8", newline="\n") as f:
            for record in examples:
                f.write(json.dumps(record, sort_keys=True) + "\n")
    if replay:
        selected = set.union(*(v for k, v in by_tag.items() if k in KINDS))
        print("Replay", len(selected), flush=True)
        panel = {r["sha256"]: r for r in previous if "expected" not in r}
        assert len(panel) == 240
        inputs = panel | {s: base[s] for s in sorted(selected)}
        replay_packs(inputs.values(), by_tag, set(panel), labels["388"] | labels["1910"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", action="store_true", help="Recompute matched pairs via .NET")
    parser.add_argument("--replay", action="store_true", help="Recompute v9 on shared pack tags")
    parser.add_argument(
        "--export", type=Path, help="New local JSONL file for confirmed pack labels"
    )
    args = parser.parse_args()
    old = load(
        QA / "measure10.jsonl", "94f6e5298f248b5afd796b2e519852044f66ea52146c0794f8c9b0c11fb6cd7c"
    )
    catalogue()
    packs(old, args.replay, args.export)
    if args.pairs:
        run_pairs(old)
