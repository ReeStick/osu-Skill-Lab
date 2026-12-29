"""Offline Tech macro-pattern comparison. Only the previously answered review IDs are scored."""

import argparse
import html
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from docs.experiments.tech_14 import QA, development, load, measurements, paired, stamp
from docs.experiments.tech_15 import audit
from tests.reference.skill_quality import recommendation_metrics

ROOT = QA / "tech16"
SOURCES = ("NeilPerry", "Mir", "hehe", "JeZag", "NM4", "NM1")
FILES = {
    "sources": "81c02b1809514f8addcf5851d3182e0358c9a319ef0d1ed47d95d69b7e6a8628",
    "trial": "be1a4b2a7d2330637cdbb8bf5ec10d33f84e5060888d32e1e7f175a5fd603762",
    "trial2": "534948cbb8df53eea3fe80faf37644d4415b269723e0a8aaecb6e0312f9692b1",
    "trial2-others": "50b92373536b9f2632c551c6b594ea542bb003ec744684d9c7143e9053dd9f91",
    "effects": "87461de0246cb87b4bd89e9cfd49072dbc67c13bebb5fcd3f4f94690a0a8ffc7",
    "local": "608ccea0f3eb8bacb5bcf5263bb7f408b97a10ce3a445c3c1cd72057846de8e9",
    "remote": "b47e3c1f3fecd5c4d3fbf33c7cf6d9e884db5b4c62e6dbb12ed15a984a3c695a",
}


def snapshot(name):
    return load(ROOT / f"{name}.jsonl", FILES[name])


def hit(result):
    return result[0] >= 0.15 and result[1] >= 16


def verify(records):
    old, _, public = measurements()
    for k, old_row in old.items():
        new = records[k]
        if (
            new["identity"] != old_row["identity_sha256"]
            or new["old"] != old_row["tech"]["is_candidate"]
            or new["slider"] != old_row["slider_tech"]["is_candidate"]
        ):
            raise ValueError("Baseline changed")
    for group in ("trial2", "trial2-others"):
        for probe in snapshot(group):
            k = probe["sha"] if group == "trial2" else "map" + str(probe["mid"])
            new = records[k]
            mass, steps, windows = probe["mix"]
            if (
                new["sha"] != probe["sha"]
                or abs(new["mass"] - mass) > 0.0000051
                or (new["steps"], new["matches"]) != (steps, windows)
                or new["candidate"] != hit(probe["mix"])
            ):
                raise ValueError("Different input or result")
    print(
        "Public, old vs macro",
        Counter((records[k]["old"], records[k]["candidate"]) for k in public),
    )


def review(records, path):
    survey, order = audit()
    export = json.loads(path.read_bytes())
    answers = {a["mid"]: a for a in export["answers"]}
    if (
        export["version"] != 15
        or export["id"] != survey
        or len(answers) != len(order)
        or len(answers) != len(export["answers"])
    ):
        raise ValueError("Wrong questionnaire")
    graded = []
    for r in order:
        answer = answers[r["mid"]]
        if answer["sid"] != r["sid"] or answer["tech"] not in ("yes", "no", "unsure", None):
            raise ValueError("Invalid answer")
        result = records.get("rev" + str(r["mid"]))
        if result is None:
            continue
        if (
            result["sha"] != r["sha"]
            or result["identity"] != r["identity"]
            or result["old"] != r["tech"]
        ):
            raise ValueError("Different review input")
        if answer["tech"] in ("yes", "no"):
            graded.append((answer["tech"] == "yes", result))
    print("Previously seen | n | precision recall F1 F0.5 | FP FN")
    for key in ("old", "candidate"):
        pairs = [(truth, r[key]) for truth, r in graded]
        scores = recommendation_metrics(pairs)
        display = " ".join(f"{m:.1%}" if m is not None else "—" for m in scores)
        print(key, len(pairs), display, pairs.count((False, True)), pairs.count((True, False)))


def development_report(records):
    data, tech, slider, mixed, _ = development()
    targets, background = paired(data, tech, slider, mixed)["tech"]
    trial = snapshot("trial")
    effects = snapshot("effects")
    methods = {"local": {k for k, r in records.items() if r["old"]}}
    for key in ("plain", "nopk", "norep", "sr", "rhythm", "mix"):
        methods[key] = {r["sha"] for r in effects if hit(r[key])}
    print("Map counts | Tech pack | Tech pairs | Unlabelled pairs")
    for name, selected in methods.items():
        print(
            name,
            *(f"{len(selected.intersection(g))}/{len(g)}" for g in (tech, targets, background)),
        )
    for low, high in ((5, 6), (6, 7), (7, float("inf"))):
        values = [
            r["avg"][0] for r in trial if r["sha"] in tech and low <= r["sr"] < high and r["avg"]
        ]
        print("Median mismatch", low, high, len(values), f"{median(values):.1%}")


def examples(records, dest):
    sources = snapshot("sources")
    lines = [
        "# Tech · 25 голов",
        "",
        "Первый ответ — локальная версия, второй — макроанализ. Время дано для NoMod. "
        "Знак «−» допускает отдельные участки ниже порога всей карты.",
        "",
        "Автор и слот служат для отбора. Числа отражают срабатывания без оценки качества. "
        "Yamiaka Steroid (4847519) по оценке владельца относится к Reading.",
    ]
    stages = {}
    for key in SOURCES:
        subset = [r for r in sources if r["key"] == key]
        maps = [records["map" + str(r["mid"])] for r in subset]
        if key.startswith("NM"):
            stages[key] = {(r["year"], r["stage"]): m for r, m in zip(subset, maps, strict=True)}
        print(
            key,
            "firings",
            len(maps),
            sum(r["old"] for r in maps),
            sum(r["candidate"] for r in maps),
        )
        lines.extend(
            [
                "",
                f"## {key}",
                "",
                "| Карта | Локально → макро | Доля пиков | 25 голов | Центр |",
                "|---|---|---:|---|---|",
            ]
        )
        for src, row in zip(subset, maps, strict=True):
            mid = row["mid"]
            caption = html.escape(f"{row['title']} ({row['version']})").replace("|", r"\|")
            if "year" in src:
                caption = str(src["year"]) + " · " + caption
            if row["examples"]:
                ex = row["examples"][0]
                times = (
                    f"{stamp(ex['start_ms'])}–{stamp(ex['end_ms'])} | "
                    f"{stamp(ex['peak_start_ms'])}–{stamp(ex['peak_end_ms'])}"
                )
            else:
                times = "— | —"
            change = " → ".join("+" if row[x] else "−" for x in ("old", "candidate"))
            lines.append(
                f"| [{caption}](https://osu.ppy.sh/beatmaps/{mid}) | {change} "
                f"| {row['mass']:.1%} | {times} |"
            )
    shared = stages["NM1"].keys() & stages["NM4"].keys()
    for key, pairs in stages.items():
        print(
            key,
            "paired firings",
            len(shared),
            *[sum(pairs[i][model] for i in shared) for model in ("old", "candidate")],
        )
    if dest:
        with dest.open("x", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--examples", type=Path)
    args = parser.parse_args()
    records = {r["k"]: r for r in snapshot("local") + snapshot("remote")}
    verify(records)
    if args.answers:
        review(records, args.answers)
    development_report(records)
    examples(records, args.examples)
