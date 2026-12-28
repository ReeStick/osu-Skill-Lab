"""Report recommendation metrics separately from positive-only pack recall."""

import json
from pathlib import Path
from statistics import mean

from tag_search_11 import QA, load, replay_map, scores, select_leaders

TAGS = ("jump", "stream", "spaced_stream", "death")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def reviews(measured):
    checks = read(QA / "verified-03.json")
    first = read(QA / "owner-01.json")
    second = read(QA / "consensus-02.json")
    (third,) = Path(".").glob("osu-review-03-*.json")
    seen = set()
    for survey, rows in enumerate([first, second, read(third)["results"]], 1):
        for r in rows:
            key = r["tag"]
            mid = r.get("id", r.get("beatmap_id"))
            check = checks.get(str(mid), {})
            if key not in TAGS or check.get("status") != "match":
                continue
            if survey == 1:
                if r["rating"] != "accepted":
                    continue
                truth = True
            elif survey == 2:
                if r["consensus"] is None:
                    continue
                truth = bool(r["consensus"])
            else:
                if type(r["rating"]) is not int:
                    continue
                truth = r["rating"] >= 2
            sha = check["local"]
            row = measured[sha]
            assert sha == check["official"] == r.get("sha", sha)
            assert mid == row["claimed_beatmap_id"] and (sha, key) not in seen
            seen.add((sha, key))
            yield key, truth, row


def metrics(pairs):
    tp = sum(y and p for y, p in pairs)
    fp = sum(not y and p for y, p in pairs)
    fn = sum(y and not p for y, p in pairs)
    ratios = [(tp, tp + fp), (tp, tp + fn), (2 * tp, 2 * tp + fp + fn)]
    return tuple(a / b if b else None for a, b in ratios)


def report(rows, models):
    for model in models:
        grouped = {k: [(y, p[model]) for key, y, p in rows if key == k] for k in TAGS}
        groups = [metrics(g) for g in grouped.values() if g]
        macro = tuple(mean(col) if None not in col else None for col in zip(*groups, strict=True))
        micro = metrics([(y, p[model]) for k, y, p in rows])
        print(model, "n", len(rows), "micro", micro, "macro", macro)
        for k, g in grouped.items():
            if g:
                print(k, len(g), metrics(g))


def main():
    old = load(
        QA / "measure10.jsonl", "94f6e5298f248b5afd796b2e519852044f66ea52146c0794f8c9b0c11fb6cd7c"
    )
    measured = {r["sha256"]: r for r in old}
    cases = list(reviews(measured))
    assert len(cases) == 25 and len({r["mapset_group"] for _, _, r in cases}) == 24
    panel, live = [], []
    for key, truth, r in cases:
        variants = scores(r, key)
        d, n = r["skills"].get(key, [0, 0])[:2]
        # Post-hoc diagnostic only. Never use these scores as release estimates.
        by_tag = {"jump": max(d, n), "death": n}.get(key, variants["trial"])
        panel.append(
            (key, truth, dict(base=d >= 0.1, trial=variants["trial"] >= 0.1, by_tag=by_tag >= 0.1))
        )
        if key == "death":
            continue
        result = replay_map(r)
        current = key in select_leaders(result["scores"], 0.1, 0.1)
        extra = (
            key == "stream"
            and result["scores"].get(key, 0) >= 0.05
            and result["coverage"][key] >= 0.1
        )
        live.append((key, truth, dict(A=current, E=current or extra)))
    report(panel, ("base", "trial", "by_tag"))
    report(live, ("A", "E"))
    packs = load(
        QA / "confirmed-tags-11.jsonl",
        "86f64dbe913e760857f94d9c33ceb161678b2a17124e775c4e49a15990d6816c",
    )
    more = load(
        QA / "packs11.jsonl", "293b97a122b3fd235f56574c9aa15607de660523edc567506fa44e4597654831"
    )
    positives = {r["sha256"] for r in packs if r["tag"] == "stream"}
    assert positives <= {r["sha256"] for r in old + more}
    for series in (None, "s16", "s24", "death", "death48"):
        found = {
            r["sha256"]
            for r in old + more
            if r["skills"].get("stream", [0])[0] >= 0.1 or series in r["skills"]
        }
        print(
            "Streams",
            series,
            len(found & positives),
            len(positives),
            "unlabelled",
            len(found - positives),
        )
    cut = {r["sha256"] for r in packs if r["tag"] == "cutstream"}
    for use_notes in (False, True):
        hits = {
            r["sha256"]
            for r in old + more
            if scores(r, "cutstream")["trial"] >= 0.1
            or (use_notes and r["ne"] >= 2 and r["skills"].get("cutstream", [0, 0])[1] >= 0.05)
        }
        panel = {r["sha256"] for r in old if "expected" not in r} - cut
        print(
            "Cutstreams",
            use_notes,
            len(hits & cut),
            len(cut),
            "panel",
            len(hits & panel),
            len(panel),
        )


if __name__ == "__main__":
    main()
