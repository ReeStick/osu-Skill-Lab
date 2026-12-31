"""Audit common inputs only. The additional reference is excluded from all deltas."""

import argparse
import asyncio
import json
from collections import Counter

from docs.experiments import compact_36 as previous
from osu_skill_lab.analysis.skill_trial import TAGS, VERSION, trial_roles
from osu_skill_lab.application.skill_profile import trial_model_id

SHA = "ee5f3d5a041a22ec53bc10d0c139754c8d8963aa115ed2a17a513bab5a044d31"
REFERENCE = 687303
REFERENCE_SHA = "70464e5c903cca029bf9309cd9914c8d59024935af761cd38b978b0c0af1c315"


def load():
    old, answers = previous.load()
    data = previous.checked(previous.QA / "trial38/final.jsonl", SHA)
    rows = list(map(json.loads, data.splitlines()))
    reports = {r["mid"]: r["report"] for r in rows}
    keys = {mid: r["source_sha256"] for mid, r in old.items()}
    keys[REFERENCE] = REFERENCE_SHA
    if reports.keys() != keys.keys() or len(reports) != len(rows):
        raise ValueError("Unexpected sample")
    model = trial_model_id()
    for mid, report in reports.items():
        trial = report["trial"]
        if report["source_sha256"] != keys[mid]:
            raise ValueError("Changed input")
        if trial["model_id"] != model or trial["version"] != VERSION:
            raise ValueError("Unexpected model")
        if trial_roles(trial["scores"], set(trial["eligible"])) != trial["roles"]:
            raise ValueError("Role mismatch")
    return old, answers, reports


def audit(old, answers, reports):
    matched = {mid: reports[mid] for mid in old}

    def counts(group, tag):
        return Counter(d["trial"]["roles"].get(tag) for d in group.values())

    for tag in TAGS:
        print(tag, counts(old, tag), counts(matched, tag))
    for group in (old, matched):
        print("leaders", Counter(len(previous.primary(d, True)) for d in group.values()))
        previous.audit(group, answers)
    print("reference", reports[REFERENCE]["trial"]["roles"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", action="store_true")
    args = parser.parse_args()
    old, answers, reports = load()
    audit(old, answers, reports)
    if args.store:
        asyncio.run(previous.store(reports))
