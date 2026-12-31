"""Re-evaluate only previously reviewed maps. Never infer negatives from tag absence."""

import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

# Historical experiment modules include file-based imports.
if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).parent.resolve())]

from docs.experiments.tag_metrics_12 import QA, load, reviews
from docs.experiments.tag_search_11 import CORPUS, DLL
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.application.skill_profile import inspect_skills
from tests.reference.skill_quality import recommendation_metrics


def evaluate(rows, tags):
    metrics = {}
    for tag in tags:
        pairs = [(truth, predicted) for name, truth, predicted in rows if name == tag]
        if {y for y, _ in pairs} != {False, True}:
            raise ValueError(f"{tag}: both positive and negative reviews are required")
        metrics[tag] = recommendation_metrics(pairs)
        print(
            tag,
            len(pairs),
            metrics[tag],
            "FP",
            pairs.count((False, True)),
            "FN",
            pairs.count((True, False)),
        )
    macro = tuple(
        mean(column) if None not in column else None
        for column in zip(*metrics.values(), strict=True)
    )
    print("macro", macro)
    return macro


def classify(entry):
    tag, truth, row = entry
    raw = (CORPUS / row["file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError("Review source changed")
    result = inspect_skills(raw, parse_osu(raw), DLL, experimental=True)
    name = tag + "s"
    current = any(f["tag"] == name and f["role"] == "primary" for f in result["families"])
    shadow = result["candidate_roles"].get(name) == "primary"
    peak = result["distribution"]["effects"].get(name)
    stable = current and peak is not None and peak["remaining_role"] == "primary"
    print(row["claimed_beatmap_id"], name, truth, current, shadow, stable, flush=True)
    return name, truth, (current, shadow, stable)


def tech_rows():
    from docs.experiments.tech_16 import audit, snapshot

    records = {r["k"]: r for r in snapshot("local") + snapshot("remote")}
    survey, order = audit()
    (path,) = Path(".").glob("osu-review-15-*.json")
    export = json.loads(path.read_bytes())
    answers = {a["mid"]: a for a in export["answers"]}
    if (
        export["version"] != 15
        or export["id"] != survey
        or len(answers) != len(order)
        or len(answers) != len(export["answers"])
    ):
        raise ValueError("Invalid Tech review")
    for r in order:
        answer = answers[r["mid"]]
        if answer["sid"] != r["sid"] or answer["tech"] not in ("yes", "no", "unsure", None):
            raise ValueError("Invalid Tech answer")
        if answer["tech"] not in ("yes", "no"):
            continue
        record = records["rev" + str(r["mid"])]
        if (
            record["sha"] != r["sha"]
            or record["identity"] != r["identity"]
            or record["old"] != r["tech"]
        ):
            raise ValueError("Changed Tech input")
        yield "tech", answer["tech"] == "yes", (record["candidate"],) * 3


def score_panel(export, panel, reports):
    """Score only explicit answers for the reserved panel, with no silent class removal."""
    from osu_skill_lab.analysis.skill_profile import TAXONOMY

    if (
        export["round"] != 35
        or export["mode"] != "NoMod"
        or export["maps"] != panel
        or not set(export["answers"]).issubset({str(m["id"]) for m in panel})
    ):
        raise ValueError("Wrong panel or unknown answer")
    tags = tuple(tag for group in TAXONOMY.values() for tag in group)
    observations = []
    versions = set()
    for m in panel:
        answers = export["answers"].get(str(m["id"]), {})
        if not set(answers).issubset({"comment", *(t.title() for t in tags)}):
            raise ValueError("Unknown review field")
        for tag in tags:
            answer = answers.get(tag.title())
            if answer is None or answer == "unsure":
                continue
            if answer not in ("yes", "no"):
                raise ValueError("Invalid answer")
            d = reports[m["id"]]
            if d["source_sha256"] != m["sha256"]:
                raise ValueError("Wrong input")
            versions.add(d["configuration_sha256"])
            predicted = (
                d["tech"]["is_candidate"]
                if tag == "tech"
                else d["candidate_roles"].get(tag) == "primary"
            )
            observations.append((tag, answer == "yes", predicted))
    if len(versions) > 1:
        raise ValueError("Mixed predictions")
    missing = []
    for tag in tags:
        yes = sum(t == tag and truth for t, truth, _ in observations)
        no = sum(t == tag and not truth for t, truth, _ in observations)
        print(tag, "yes", yes, "no", no)
        if min(yes, no) < 10:
            missing.append(tag)
    if missing:
        print("Insufficient independent reviews:", ", ".join(missing))
        return None
    return evaluate(observations, tags)


if __name__ == "__main__":
    old = load(
        QA / "measure10.jsonl", "94f6e5298f248b5afd796b2e519852044f66ea52146c0794f8c9b0c11fb6cd7c"
    )
    cases = [row for row in reviews({r["sha256"]: r for r in old}) if row[0] in ("jump", "stream")]
    with ProcessPoolExecutor(max_workers=2) as pool:
        graded = list(pool.map(classify, cases))
    tech = list(tech_rows())
    for i, variant in enumerate(("primary", "with-sliders", "primary-outside-peak")):
        print(variant)
        rows = [(name, y, p[i]) for name, y, p in graded + tech]
        evaluate(rows, ("jumps", "streams"))
        evaluate(rows, ("jumps", "streams", "tech"))
