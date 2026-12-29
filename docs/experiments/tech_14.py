"""Reproduce the Tech development comparison from the local, frozen QA snapshots."""

import argparse
import html
from collections import Counter
from pathlib import Path

from tag_search_11 import QA, load, sources

from osu_skill_lab.analysis.tech import RULE

SLIDER = {"13950", "10704", "18147", "8297"}


def development():
    rows = load(
        QA / "measure10.jsonl", "94f6e5298f248b5afd796b2e519852044f66ea52146c0794f8c9b0c11fb6cd7c"
    ) + load(
        QA / "packs11.jsonl", "293b97a122b3fd235f56574c9aa15607de660523edc567506fa44e4597654831"
    )
    allowed = {r["sha256"] for r in rows}
    metadata = {r["sha256"]: r for r in sources()[0] if r["sha256"] in allowed}
    packs = load(
        QA / "tech14-packs.json",
        "dbf1d5bb3795c34b13671675697ea50cfb9280c24fccfb51000d83bc5283be62",
    )
    tech, slider, mixed = Counter(), Counter(), Counter()
    for key, pack in packs.items():
        if pack["fav"] <= 0 or not set(pack["shas"]) <= metadata.keys():
            raise ValueError("Unexpected pack or file outside development")
        if pack["kind"] == "tech":
            tech.update(pack["shas"])
        else:
            mixed.update(pack["shas"])
            if key in SLIDER:
                slider.update(pack["shas"])
    return metadata, tech, slider, mixed, set(packs["18147"]["shas"])


def paired(metadata, tech, slider, mixed):
    groups = {k: row["mapset_group"] for k, row in metadata.items()}
    stars = {k: row["star_rating"] for k, row in metadata.items()}
    slider_sets = {groups[k] for k in mixed}
    excluded = {groups[k] for k in tech} | slider_sets
    remaining = [k for k in metadata if groups[k] not in excluded]
    panels = {}
    for name, keys in (
        ("slider_tech", slider),
        ("tech", {k for k in tech if groups[k] not in slider_sets}),
    ):
        seen, positive, background = set(), set(), set()
        for k in sorted(keys):
            if groups[k] in seen:
                continue
            other = min(remaining, key=lambda x: abs(stars[x] - stars[k]))
            if abs(stars[other] - stars[k]) > 0.08:
                continue
            positive.add(k)
            background.add(other)
            seen.add(groups[k])
            remaining = [x for x in remaining if groups[x] != groups[other]]
        panels[name] = positive, background
    return panels


def measurements():
    results = dict(
        load(
            QA / "tech14-reviewed.jsonl",
            "fe4b59d03baaf6373cd97c5be6c408158505adcbf6bbed755bb9cca093de0e92",
        )
    )
    public = {
        k: r["sha"]
        for k, r in load(
            QA / "v6-catalogue-inputs.json",
            "d9882198247612efda40e861d4d5d52e1d08cb10ab5e45cb9d550093275b81f5",
        ).items()
        if r["verified"] or r["source"]
    }
    if any(results[k]["source_sha256"] != sha for k, sha in public.items()):
        raise ValueError("Public catalogue checksum mismatch")
    prototypes = {}
    for filename, digest in (
        ("compare", "c14f5bd1640011f0ecb34a999aee186b43e280dcb355d834c5ed91f8198dfd43"),
        ("D", "00bcb8f3743739caaf4762c8c832e213d004ce5a38cb1c17188d7d3e4293a7be"),
        ("F", "61878612a92c237bbc5c70b26c044d15a5855e7d8ee866e2bbe85d3ac20edaf8"),
    ):
        for k, row in load(QA / f"tech14-{filename}.jsonl", digest):
            prototypes.setdefault(k, {}).update(row)
    return results, prototypes, set(public)


def fraction(found, pool):
    return f"{len(found.intersection(pool))}/{len(pool)}"


def check(prototypes, results, tag, model):
    for k, row in prototypes.items():
        d, n, sections, _ = row[model]
        observed = results[k][tag]
        if (
            abs(d - observed["difficulty_share"]) > 1e-7
            or abs(n - observed["coverage"]) > 1e-7
            or sections != observed["sections"]
        ):
            raise ValueError("Prototype and implementation disagree")
    hits = {k for k, row in results.items() if row[tag]["is_candidate"]}
    if hits.intersection(prototypes) != decisions(prototypes, model):
        raise ValueError("Different decisions on development files")
    return hits


def decisions(prototypes, model):
    # The original comparison required two sections. Check the sustained case separately.
    return {
        k
        for k, row in prototypes.items()
        if row[model][0] >= RULE.min_difficulty
        and row[model][1] >= RULE.min_coverage
        and row[model][2] >= 2
    }


def stamp(ms):
    minutes, rest = divmod(round(ms), 60000)
    return f"{minutes}:{rest // 1000:02}.{rest % 1000:03}"


def catalogue(path, results, selections):
    lines = [
        "# Tech и Slider Tech · NoMod",
        "",
        "Публичный каталог на 28.12.2026 · tech-candidates/1 · 339 карт.",
        "Все кандидаты Slider Tech также входят в Tech. Каждая карта приведена один раз.",
        "Доли сложности и нот относятся к указанному тегу. Таймкод выделяет пять голов",
        "внутри самого сложного найденного участка. Кандидаты ещё не проверены игроками.",
    ]
    for tag, pool, name in selections:
        lines.extend(
            [
                "",
                f"## {name} · {len(pool)}",
                "",
                "| Карта и сложность | SR | Доля сложности | Ноты | Пять голов | Признаки |",
                "|---|---:|---:|---:|---|---|",
            ]
        )
        for k in sorted(pool, key=lambda k: (results[k]["stars"], int(k))):
            row = results[k]
            result = row[tag]
            w = result["examples"][0]["window"]
            label = html.escape(f"{row['title']} [{row['diff']}]")
            for char in "\\|[]*_\x60":
                label = label.replace(char, "\\" + char)
            evidence = []
            if w["slider_tech"]:
                evidence.append(f"слайдеров {w['sliders']}")
                if w["slider_speed_change"]:
                    evidence.append("перепад скорости слайдеров")
                if w["shaped_or_repeated_sliders"]:
                    evidence.append("изгиб или повтор")
            elif w["slider_control"]:
                evidence.append("контроль слайдера")
            if w["rhythm_changes"] >= 2:
                evidence.append("смены ритма")
            if w["velocity_changes"] >= 2:
                evidence.append("перепады скорости прыжков")
            if w["fast_exits"]:
                evidence.append(f"быстрых выходов {w['fast_exits']}")
            lines.append(
                f"| [{label}](https://osu.ppy.sh/beatmaps/{int(row['mid'])}) "
                f"| {row['stars']:.2f} | {result['difficulty_share']:.1%} "
                f"| {result['coverage']:.1%} | {stamp(w['start_ms'])}–{stamp(w['end_ms'])} "
                f"| {', '.join(evidence)} |"
            )
    with path.open("x", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, help="Write a new local Markdown file")
    args = parser.parse_args()
    metadata, tech, slider, mixed, pack = development()
    panels = paired(metadata, tech, slider, mixed)
    results, prototypes, public = measurements()
    expected = set(tech) | set(mixed) | panels["tech"][1] | panels["slider_tech"][1]
    if set(prototypes) != expected or results.keys() != expected | public:
        raise ValueError("Unexpected study population")
    output = {}
    for tag, source, variants in (
        ("tech", tech, ["A", "B", "C", "D", "E", "H"]),
        ("slider_tech", slider, ["SB", "SC", "SD", "SH"]),
    ):
        hits = check(prototypes, results, tag, variants[-1])
        output[tag] = hits & public
        print(tag, "catalogue", fraction(hits, public))
        print("model, pack hits, paired hits, unlabelled triggers")
        for model in variants:
            selected = decisions(prototypes, model)
            print(model, *(fraction(selected, pool) for pool in (source, *panels[tag])))
        for lower, upper in [(5, 6), (6, 7), (7, float("inf"))]:
            pool = {k for k in source if lower <= metadata[k]["star_rating"] < upper}
            print(f"{lower}–{upper}★", fraction(hits, pool))
        for multiple in (False, True):
            pool = {k for k, count in source.items() if (count > 1) == multiple}
            print("multiple packs" if multiple else "one pack", fraction(hits, pool))
        if tag == "slider_tech":
            print("including mixed", fraction(hits, mixed))
            print("pack 18147", fraction(hits, pack), "outside", fraction(hits, set(slider) - pack))
    if any(
        r["slider_tech"]["is_candidate"] and not r["tech"]["is_candidate"] for r in results.values()
    ):
        raise ValueError("Slider Tech without Tech")
    if args.catalogue:
        catalogue(
            args.catalogue,
            results,
            [
                ("slider_tech", output["slider_tech"], "Slider Tech"),
                ("tech", output["tech"] - output["slider_tech"], "Другие карты Tech"),
            ],
        )


if __name__ == "__main__":
    main()
