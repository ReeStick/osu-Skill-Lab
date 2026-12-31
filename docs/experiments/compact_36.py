"""Audit the v3 trial on a development panel. Never turn free text into labels."""

import argparse
import asyncio
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from osu_skill_lab.analysis.skill_profile import TAXONOMY
from osu_skill_lab.analysis.skill_trial import TAGS, trial_roles
from osu_skill_lab.application.skill_profile import trial_model_id
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.database import Database
from osu_skill_lab.infrastructure.trial_repository import save_trial
from tests.reference.skill_quality import recommendation_metrics

QA = Path(".tools/lab-qa")
PANEL_SHA = "efd5ce61717adafcaf4f94db2ffe357069559d06b9a5f8896a1c3ae5dec84cd9"
TRIAL_SHA = "7d5a414a0d10b2eb1ab90e92db023f2382a5e62ae4c4d4bc69760f81ee752c97"
BASE_SHA = "5b9a5b71e716f071322ad864d05968d2b1c025e3ce7422676bb1cf7c252d7429"


def checked(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Changed snapshot {path}")
    return data


def load():
    panel = json.loads(checked(QA / "review34/panel.json", PANEL_SHA))
    export = json.loads(Path("osu-review-35.json").read_bytes())
    if export["round"] != 35 or export["mode"] != "NoMod" or export["maps"] != panel:
        raise ValueError("Wrong panel")
    answers = {m["id"]: export["answers"].get(str(m["id"]), {}) for m in panel}
    if set(export["answers"]) - set(map(str, answers)):
        raise ValueError("Unknown reviewed difficulty")
    old = {
        r["mid"]: r["report"]
        for r in map(json.loads, checked(QA / "echo35/replay.jsonl", BASE_SHA).splitlines())
    }
    rows = list(map(json.loads, checked(QA / "trial36/compact.jsonl", TRIAL_SHA).splitlines()))
    reports = {r["mid"]: r["report"] for r in rows}
    keys = {m["id"]: m["sha256"] for m in panel if answers[m["id"]]}
    if reports.keys() != old.keys() | keys.keys() or len(reports) != len(rows):
        raise ValueError("Duplicate or incomplete sample")
    model = "53cd527bfc4c2de4aec2642b3ca707b8d7569e29a32b56247caee91484b771c0"
    for mid, d in reports.items():
        trial = d["trial"]
        if trial["model_id"] != model or trial_roles(trial["scores"]) != trial["roles"]:
            raise ValueError("Trial version mismatch")
        if mid in keys:
            if d["source_sha256"] != keys[mid]:
                raise ValueError("Changed review input")
        elif {k: v for k, v in d.items() if k != "trial"} != old[mid]:
            raise ValueError("Changed baseline")
    return reports, answers


def primary(d, compact):
    if compact:
        return {k for k, v in d["trial"]["roles"].items() if v == "primary"}
    names = {k for k, v in d["candidate_roles"].items() if v == "primary"}
    return names | ({"tech"} if d["tech"]["is_candidate"] else set())


def audit(reports, answers):
    old_names = [k for group in TAXONOMY.values() for k in group]
    for values in answers.values():
        for key, answer in values.items():
            if key != "comment" and (
                key.lower() not in old_names or answer not in {"yes", "no", "unsure"}
            ):
                raise ValueError("Bad review")
    for label, companion in (
        ("Flow Aim", "Alternate"),
        ("Aim Control", "Alternate"),
        ("Rhythm", "Finger Control"),
    ):
        print(
            label,
            "positive with",
            companion,
            Counter(a[companion] for a in answers.values() if a.get(label) == "yes"),
        )
    for compact in (False, True):
        print("compact", compact)
        eligible = []
        pooled = []
        for tag in TAGS if compact else old_names:
            cases = [
                (a[tag.title()] == "yes", tag in primary(reports[mid], compact))
                for mid, a in answers.items()
                if a.get(tag.title()) in ("yes", "no")
            ]
            if not cases:
                continue
            counts = [
                cases.count(pair)
                for pair in [(True, True), (False, True), (True, False), (False, False)]
            ]
            print(tag, counts)
            # Same question with explicit positives and negatives in both models.
            # Finger Control changed meaning after absorbing rhythm evidence.
            if tag in TAGS and tag != "finger control" and {y for y, _ in cases} == {True, False}:
                eligible.append(recommendation_metrics(cases))
                pooled.extend(cases)
        print("micro", len(pooled), recommendation_metrics(pooled))
        print(
            "descriptive macro on shared labels",
            len(eligible),
            [mean(col) if None not in col else None for col in zip(*eligible, strict=True)],
        )
        for label, group in [
            ("prior", [d for m, d in reports.items() if m not in answers]),
            ("panel", [d for m, d in reports.items() if m in answers]),
        ]:
            print(label, len(group), "leaders", Counter(len(primary(d, compact)) for d in group))
    print(
        "trial hits",
        Counter(
            k for d in reports.values() for k, v in d["trial"]["roles"].items() if v != "present"
        ),
    )


async def store(reports):
    if any(d["trial"]["model_id"] != trial_model_id() for d in reports.values()):
        raise ValueError("Historical snapshot. Use compact_38.py for the current model.")
    eligible = {d["source_sha256"]: set(d["trial"]["eligible"]) for d in reports.values()}
    scores = {d["source_sha256"]: d["trial"]["scores"] for d in reports.values()}
    if len(scores) != len(reports):
        raise ValueError("Ambiguous trial")
    db = Database(Settings(database_timeout_seconds=30))
    try:
        async with db.session() as session, session.begin():
            print(
                "new trial projections",
                await save_trial(session, trial_model_id(), scores, eligible),
            )
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", action="store_true")
    args = parser.parse_args()
    reports, answers = load()
    audit(reports, answers)
    if args.store:
        asyncio.run(store(reports))
