"""Known-answer NM fixtures for the eight local patterns, including negative controls."""

from itertools import accumulate
from math import cos, sin, tau
from pathlib import Path
from typing import get_args

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.pattern_candidates import Kind
from osu_skill_lab.application.segment_preparation import prepare_segments
from tests.reference.skill_quality import interval_metrics
from tests.unit.test_difficulty import HEADER


def controls() -> list[tuple[str, bytes, dict[str, list[tuple[float, float]]]]]:
    examples: list[tuple[str, bytes, dict[str, list[tuple[float, float]]]]] = []

    def circles(name: str, xs: list[tuple[int, int]], dt: int, tags: list[str]) -> None:
        data = (
            HEADER + "".join(f"{x},{y},{1000 + i * dt},1,0\n" for i, (x, y) in enumerate(xs))
        ).encode()
        examples.append((name, data, {k: [(1000, 1000 + (len(xs) - 1) * dt)] for k in tags}))

    for n, name, types in [(7, "burst", ["burst"]), (14, "stream", ["stream"])]:
        circles(name, [(20 + i * 20, 120) for i in range(n)], 80, types)
        circles(
            "spaced_" + name,
            [
                (round(256 + 145 * cos(i * tau / 10)), round(192 + 145 * sin(i * tau / 10)))
                for i in range(n)
            ],
            80,
            [*types, "spaced_" + name],
        )
    circles("triangular jumps", [(40, 40), (420, 40), (250, 330)] * 4, 160, ["jump"])
    circles("axis reversal", [(40, 140), (360, 140)] * 5, 201, ["linear_jump"])
    circles("slow taps", [(40, 140), (70, 140)] * 6, 400, [])
    circles(
        "isolated cut",
        [(x, 120) for x in accumulate([20, *([20] * 4), 105, *([20] * 6)])],
        80,
        ["stream"],
    )
    examples[-1][2]["cutstream"] = [(1160, 1560)]
    # Three consecutive broad slider exits.
    text = (
        HEADER
        + "40,80,1000,2,0,L|68:80,1,28\n430,80,1250,2,0,L|402:80,1,28\n"
        + "40,80,1500,2,0,L|68:80,1,28\n430,80,1750,1,0\n"
    )
    examples.append(("slider sequence", text.encode(), {"slider_jump": [(1000, 1750)]}))
    return examples


def evaluate_controls(reference: Path) -> dict[str, tuple[int, int, int]]:
    counts = {k: (0, 0, 0) for k in get_args(Kind)}
    for _, data, truth in controls():
        snapshot = prepare_segments(data, parse_osu(data), reference)
        if snapshot.status != "complete":
            raise ValueError(snapshot.error_code)
        for k in counts:
            predictions = [
                (p.start_ms, p.end_ms)
                for p in snapshot.candidates
                if p.candidate == k and (k != "slider_jump" or p.note_count >= 3)
            ]
            tp, fp, fn, *_ = interval_metrics(predictions, truth.get(k, []))
            a, b, c = counts[k]
            counts[k] = (a + tp, b + fp, c + fn)
    return counts


if __name__ == "__main__":
    import sys

    print(evaluate_controls(Path(sys.argv[1])))
