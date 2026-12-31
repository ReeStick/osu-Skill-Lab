"""Join direct EchoSu votes to exact, screened public v14 inputs. No negative labels."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

TAGS = {
    22: "jumps",
    5: "streams",
    42: "bursts",
    15: "sliders",
    18: "aim control",
    93: "flow aim",
    74: "precision",
    8: "speed",
    4: "stamina",
    28: "finger control",
    60: "alternate",
    51: "reading",
    171: "rhythm",
    16: "tech",
}
ROOT = Path(".tools/lab-qa/echo35")


def cohort(sid: int) -> str:
    # Only development groups. This is not a labelled validation set.
    h = hashlib.sha256(f"echosu/35/set/{sid}".encode()).digest()
    return "test" if int.from_bytes(h[:4], "big") % 5 == 0 else "train"


def match_tag(snapshot, tag, catalogue, excluded, check):
    if snapshot["tag"] != tag or tag not in TAGS:
        raise ValueError("Wrong EchoSu tag")
    seen = set()
    for vote in snapshot["rows"]:
        mid, sid, n = vote["mid"], vote["sid"], vote["votes"]
        if (
            vote["tag"] != tag
            or any(type(i) is not int or i < 1 for i in [sid, mid, n])
            or mid in seen
        ):
            raise ValueError("Missing or repeated direct positive")
        seen.add(mid)
        if sid in excluded:
            continue
        candidates = catalogue.get(mid, [])
        if len(candidates) != 1 or candidates[0]["sid"] != sid:
            continue
        row = candidates[0]
        check([(sid, mid, row["md5"])])
        yield {**row, "cohort": cohort(sid), "tag_id": tag, "tag": TAGS[tag], "votes": n}


def combine(rows):
    by_mid = {}
    hashes = defaultdict(set)
    for row in rows:
        meta = {k: v for k, v in row.items() if k not in ("tag_id", "tag", "votes", "analysis_id")}
        mid = row["mid"]
        hashes[row["sha256"]].add(mid)
        hashes[row["md5"]].add(mid)
        current = by_mid.setdefault(mid, {**meta, "positive": []})
        if any(current[k] != v for k, v in meta.items()):
            raise ValueError("Conflicting difficulty metadata")
        if any(label["tag_id"] == row["tag_id"] for label in current["positive"]):
            raise ValueError("Duplicate positive")
        current["positive"].append({k: row[k] for k in ("tag_id", "tag", "votes")})
    return [
        r
        for mid, r in sorted(by_mid.items())
        if len(hashes[r["sha256"]]) == len(hashes[r["md5"]]) == 1
    ]


def snapshot_path(tag):
    return Path(f".tools/manual34-{tag}.json") if tag in (22, 5, 42) else ROOT / f"votes-{tag}.json"


def write_dataset(catalogue, excluded, check):
    rows = []
    sources = {}
    for tag in TAGS:
        raw = snapshot_path(tag).read_bytes()
        snap = json.loads(raw)
        sources[tag] = {
            "at": snap["at"],
            "sha256": hashlib.sha256(raw).hexdigest(),
            "found": snap["size"],
        }
        rows.extend(match_tag(snap, tag, catalogue, excluded, check))
    data = combine(rows)
    check([(r["sid"], r["mid"], r["md5"]) for r in data])
    dest = ROOT / "positive.jsonl"
    content = "".join(json.dumps(r, sort_keys=True) + "\n" for r in data).encode()
    dest.write_bytes(content)
    meta = {
        "version": "echo-positive/35",
        "mode": "osu",
        "sources": sources,
        "sha256": hashlib.sha256(content).hexdigest(),
        "maps": len(data),
        "sets": len({r["sid"] for r in data}),
        "labels": sum(len(r["positive"]) for r in data),
    }
    (ROOT / "manifest.json").write_text(json.dumps(meta, indent=2))
    print(meta["maps"], meta["sets"], meta["labels"], meta["sha256"])
    print(Counter(r["cohort"] for r in data))
    print(Counter(p["tag"] for r in data for p in r["positive"]))


def verified_rows():
    manifest = json.loads((ROOT / "manifest.json").read_bytes())
    raw = (ROOT / "positive.jsonl").read_bytes()
    if (
        manifest["version"] != "echo-positive/35"
        or hashlib.sha256(raw).hexdigest() != manifest["sha256"]
    ):
        raise ValueError("Dataset has changed")
    for tag in TAGS:
        if (
            hashlib.sha256(snapshot_path(tag).read_bytes()).hexdigest()
            != manifest["sources"][str(tag)]["sha256"]
        ):
            raise ValueError("Source has changed")
    data = [json.loads(line) for line in raw.splitlines()]
    for key in ("sha256", "md5", "mid"):
        if len({r[key] for r in data}) != manifest["maps"] or len(data) != manifest["maps"]:
            raise ValueError(f"Duplicated or missing {key}")
    for r in data:
        if r["cohort"] != cohort(r["sid"]) or not r["positive"]:
            raise ValueError("Invalid group or map without a direct vote")
        if len({p["tag_id"] for p in r["positive"]}) != len(r["positive"]):
            raise ValueError("Repeated label")
        for p in r["positive"]:
            if TAGS[p["tag_id"]] != p["tag"] or p["votes"] < 1:
                raise ValueError("Unknown or empty positive")
    return sorted(data, key=lambda r: r["sha256"])


def sample(rows):
    # Limit by tag *before* predicting. Score each labelled difficulty once per tag.
    for split in ("train", "test"):
        for tag in TAGS.values():
            batch = [
                r
                for r in rows
                if r["cohort"] == split
                and r["sr"] >= 4
                and tag in {p["tag"] for p in r["positive"]}
            ]
            for r in batch[:12]:
                yield split, tag, r


def report():
    from statistics import median, quantiles

    rows = verified_rows()
    print("Cohorts", Counter(r["cohort"] for r in rows))
    print("Votes", Counter(p["tag"] for r in rows for p in r["positive"]))
    cases = list(sample(rows))
    records = [json.loads(line) for line in (ROOT / "replay.jsonl").read_bytes().splitlines()]
    predictions = {r["mid"]: r["report"] for r in records}
    if len(predictions) != len(records) or predictions.keys() != {r["mid"] for _, _, r in cases}:
        raise ValueError("Incomplete or unexpected sample")
    versions = {d["configuration_sha256"] for d in predictions.values()}
    if len(versions) != 1:
        raise ValueError("Mixed versions")
    print("Configuration", versions.pop())
    times = [r["seconds"] for r in records]
    print("Seconds median/p95", median(times), quantiles(times, n=100, method="inclusive")[94])
    counts = defaultdict(Counter)
    for split, tag, r in cases:
        d = predictions[r["mid"]]
        if d["source_sha256"] != r["sha256"]:
            raise ValueError("Input changed")
        if tag == "tech":
            found = d["tech"]["windows"] > 0
            primary = d["tech"]["is_candidate"]
        else:
            found = tag in d["candidate_roles"]
            primary = d["candidate_roles"].get(tag) == "primary"
        counts[tag, split].update(total=1, found=int(found), primary=int(primary))
    for tag in TAGS.values():
        print(
            tag,
            *(
                tuple(counts[tag, c][k] for k in ("found", "total", "primary"))
                for c in ("train", "test")
            ),
        )
    # Report competition without treating each missing vote as a rejection.
    for skill in ("flow aim", "speed", "precision"):
        top = Counter()
        for _, tag, row in cases:
            if skill == tag:
                evidence = predictions[row["mid"]]["candidate_evidence"]
                top[next((v["tag"] for v in evidence if v["tag"] != "sliders"), None)] += 1
        print("Highest ability on", skill, top)
    print(
        "Different v3 role outside peak",
        sum(
            any(
                f["role"] != d["distribution"]["effects"].get(f["tag"], {}).get("remaining_role")
                for f in d["families"]
            )
            for d in predictions.values()
        ),
    )
    print(
        "Demotions after adding sliders",
        sum(
            any(
                f["role"] == "primary" and d["candidate_roles"][f["tag"]] != "primary"
                for f in d["families"]
            )
            for d in predictions.values()
        ),
    )
    for split in ("train", "test"):
        unique = {r["mid"] for c, _, r in cases if c == split}
        print(split, len(unique), sum((counts[tag, split] for tag in TAGS.values()), Counter()))
        print(
            "leaders",
            Counter(
                sum(x == "primary" for x in predictions[mid]["candidate_roles"].values())
                + int(predictions[mid]["tech"]["is_candidate"])
                for mid in unique
            ),
        )
        print(
            "roles lost outside peak",
            sum(
                any(
                    f["role"] == "primary"
                    and predictions[mid]["distribution"]["effects"]
                    .get(f["tag"], {})
                    .get("remaining_role")
                    != "primary"
                    for f in predictions[mid]["families"]
                )
                for mid in unique
            ),
        )


if __name__ == "__main__":
    report()
