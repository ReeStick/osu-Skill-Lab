"""Fixed positive-only samples. No map access, model imports or validation exports."""

import argparse
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, TypedDict

QA = Path(".tools/lab-qa")
OUT = QA / "tags17"
MANIFEST = Path("data/unpacked_osu_maps/local-songs-gt5/manifest.jsonl")
SLIDER = {"13950", "10704", "18147", "8297"}
ALIAS = {"aTurn": "alternate", "death": "deathstream", "speed14": "speed", "scaled": "burst"}
TAGS = (
    "jump",
    "stream",
    "deathstream",
    "alternate",
    "speed",
    "burst",
    "cutstream",
    "spaced_stream",
    "tech",
    "slider_tech",
)
QUOTAS = {tag: 10 if tag == "spaced_stream" else 20 for tag in TAGS}
FRESH = ("test", "validation", "replacement")
ROLES = ("train", *FRESH)
DIGESTS = {
    "train": "edf6cb77a11f33aece679895fdaec8198679c0a56e60ae41c47ea97e63877f38",
    "test": "cd4e4404d7c17d7095fd779c4189a9112d18ff30591244bd7c88f8861f253d84",
    "validation": "3cf9d4e4264872dc9d8cf10bf45d479b002d015bd6411ca113056934643bf510",
    "replacement": "2f519b3ebb08dbec58869237bdff4bad0c15f8fb84e8b44f3768ff592fa1f882",
    "assigned": "128f412ee5e9c5235c4da9bd44a2efdd667aa8984878e7e1644e3b614fedd85b",
}

# Round 18 retired only the Tech slice. Keep round 17 immutable for replay.
# The active validation and replacement panels are unchanged in round 19.
CURRENT = QA / "tech18"
REGISTRY = QA / "consistency19" / "assigned.json"
REGISTRY_SHA = "a09affae8962daa1080e53c579145eaa12436f4fdd785c0fb917ec66ab2f3ca2"
CURRENT_DIGESTS = {
    "validation": "59e9a46b33573e284823570c3c136949286eb21e477c2967368144c3d00555ab",
    "replacement": "b0242ea3e19276d52cd2a77409a85730d329fc98602aaf6cabe6f1e3e914bb07",
    "assigned": "81433c8202073b1113c21fe41ef2c2fcdefe130c44e6e362e7308e9532d98b7f",
}


class Entry(TypedDict):
    tag: str
    pack: str
    sid: int
    mid: int
    md5: str
    sha256: str | None


class Pack(TypedDict):
    id: str
    likes: int
    entries: list[tuple[int, int, str]]


class History(TypedDict):
    sid: set[int]
    mid: set[int]
    md5: set[str]


type Training = dict[tuple[str, int, int], str]


def checked(path: Path, expected: str) -> bytes:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Unexpected snapshot {path.name}")
    return raw


def load(path: Path, expected: str) -> Any:
    raw = checked(path, expected)
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in raw.splitlines()]
    return json.loads(raw)


def inputs() -> tuple[list[Pack], dict[str, str], Training, History]:
    manifest = load(MANIFEST, "2ec3ce106aa26f587e478cd0f4234dd1b1f4ba14d31885c3d0fd2a0a3030ac1b")
    matches = load(
        QA / "ocmatch.json", "b7b587d332046cad165b1d67058a17984c451d538f920225ed767e8eb738ab83"
    )
    tech = load(
        QA / "tech14-packs.json", "dbf1d5bb3795c34b13671675697ea50cfb9280c24fccfb51000d83bc5283be62"
    )
    known = load(
        QA / "confirmed-tags-11.jsonl",
        "86f64dbe913e760857f94d9c33ceb161678b2a17124e775c4e49a15990d6816c",
    )
    packs = load(
        QA / "tags17-index.jsonl",
        "44b08af41697252ea77bc15d17d8dcecc4d7525a28b3ce23ace8cc076559162d",
    )
    history = load(
        QA / "tags17-exclusions.json",
        "9fe8db6a63b695423f394939f61c8569918bd1ae35235918bf8a086a5c630069",
    )
    tags = {k: ALIAS.get(v["key"], v["key"]) for k, v in matches.items() if v["fav"] > 0}
    tags.update(
        {
            k: v["kind"]
            for k, v in tech.items()
            if v["fav"] > 0 and (v["kind"] == "tech" or k in SLIDER)
        }
    )
    if {p["id"] for p in packs} != tags.keys() or set(tags.values()) != set(TAGS):
        raise ValueError("Unexpected source list")
    files = {r["sha256"]: r for r in manifest}
    trained = {}
    evidence = [(str(s["id"]), r["sha256"]) for r in known for s in r["positive_sources"]]
    evidence += [(k, sha) for k, v in tech.items() if k in tags for sha in v["shas"]]
    for pack, sha in evidence:
        r = files[sha]
        sid, mid = r["claimed_beatmap_set_id"], r["claimed_beatmap_id"]
        if str(sid) == r["mapset_group"]:
            trained[pack, sid, mid] = sha
    exclusions = History(sid=set(history["sid"]), mid=set(history["mid"]), md5=set(history["md5"]))
    return packs, tags, trained, exclusions


def split(
    packs: list[Pack],
    tags: dict[str, str],
    trained: Training,
    history: History,
    quotas: dict[str, int],
) -> dict[str, list[Entry]]:
    """Take a single difficulty per set across tags. Match fresh triples by source."""
    seen = set(history["sid"])
    mids: dict[int, tuple[int, str]] = {}
    checksums: dict[str, int] = {}
    candidates: list[Entry] = []
    for pack in packs:
        key = pack["id"]
        if pack["likes"] < 1:
            raise ValueError("Unconfirmed source")
        for sid, mid, md5 in pack["entries"]:
            if (
                min(sid, mid) <= 0
                or not re.fullmatch("[0-9a-f]{32}", md5)
                or (mid in mids and mids[mid] != (sid, md5))
                or (md5 in checksums and checksums[md5] != mid)
            ):
                raise ValueError("Ambiguous input identity")
            mids[mid] = sid, md5
            checksums[md5] = mid
            sha = trained.get((key, sid, mid))
            if sha or mid in history["mid"] or md5 in history["md5"]:
                seen.add(sid)
            candidates.append(Entry(tag=tags[key], pack=key, sid=sid, mid=mid, md5=md5, sha256=sha))

    panels: dict[str, list[Entry]] = {role: [] for role in ROLES}
    used: set[int] = set()
    rng = random.Random(17291226)
    for training, roles in ((True, ("train",)), (False, FRESH)):
        groups: defaultdict[str, defaultdict[int, list[Entry]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for row in candidates:
            eligible = bool(row["sha256"]) if training else row["sid"] not in seen
            if eligible:
                groups[row["tag"]][row["sid"]].append(row)
        for tag in sorted(quotas, key=lambda t: (len(groups[t]), t)):
            sets = sorted(groups[tag].keys() - used)
            rng.shuffle(sets)
            waiting: defaultdict[str, list[Entry]] = defaultdict(list)
            count = 0
            for sid in sets:
                row = rng.choice(groups[tag][sid])
                batch = waiting[row["pack"]]
                batch.append(row)
                if len(batch) == len(roles):
                    for role, item in zip(roles, batch, strict=True):
                        panels[role].append(item)
                        used.add(item["sid"])
                    batch.clear()
                    count += 1
                    if count == quotas[tag]:
                        break
            if count != quotas[tag]:
                raise ValueError(f"Insufficient distinct groups for {tag}")
    return panels


def encode(rows: list[Entry] | list[str]) -> bytes:
    return json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()


def fingerprints(sid: int, mid: int, md5: str) -> set[str]:
    if min(sid, mid) <= 0 or not re.fullmatch("[0-9a-f]{32}", md5):
        raise ValueError("Incomplete map identity")
    keys = (f"set/{sid}", f"map/{mid}", f"md5/{md5}")
    return {hashlib.sha256(key.encode()).hexdigest() for key in keys}


def registry(panels: dict[str, list[Entry]]) -> bytes:
    # Unlabelled union for screening new sources without opening the panels.
    keys: set[str] = set()
    for rows in panels.values():
        for r in rows:
            identity = fingerprints(r["sid"], r["mid"], r["md5"])
            if keys & identity:
                raise ValueError("Repeated mapset, difficulty or file")
            keys.update(identity)
    return encode(sorted(keys))


def check_external(batch: list[tuple[int, int, str]]) -> None:
    """Reject overlaps before inspecting an outside sample, e.g. tournament maps."""
    keys = set(load(REGISTRY, REGISTRY_SHA))
    if any(keys & fingerprints(*item) for item in batch):
        raise ValueError("Batch overlaps assigned groups")


def build() -> None:
    panels = split(*inputs(), QUOTAS)
    payloads = {role: encode(rows) for role, rows in panels.items()}
    payloads["assigned"] = registry(panels)
    if {k: hashlib.sha256(v).hexdigest() for k, v in payloads.items()} != DIGESTS:
        raise ValueError("Changed membership")
    OUT.mkdir(exist_ok=True)
    for role, raw in payloads.items():
        path = OUT / f"{role}.json"
        if path.exists():
            checked(path, DIGESTS[role])
        else:
            with path.open("xb") as dest:
                dest.write(raw)


def verify() -> None:
    # Verify closed files as opaque bytes. Never show individual IDs or labels.
    checked(REGISTRY, REGISTRY_SHA)
    for role in DIGESTS:
        checked(OUT / f"{role}.json", DIGESTS[role])
    for role, expected in CURRENT_DIGESTS.items():
        checked(CURRENT / f"{role}.json", expected)


def development(role: str, tag: str) -> list[Entry]:
    """The only public reader for hypothesis work. Unknown inputs fail closed."""
    if role not in ("train", "test") or tag not in QUOTAS:
        raise ValueError("Expected train or test and a registered tag")
    verify()
    rows = load(OUT / f"{role}.json", DIGESTS[role])
    return [row for row in rows if row["tag"] == tag]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Recreate round 17 metadata only")
    if parser.parse_args().build:
        build()
    verify()
    print("After round 19 | presence only | groups per role", sum(QUOTAS.values()), "|", QUOTAS)
    print("Recommendation validation unavailable | no independent yes/no panel")
