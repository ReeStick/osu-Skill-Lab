"""Render five measured circles from each selected span. Run as a module from the repo root."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import httpx
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

from osu_skill_lab.analysis.circle_windows import measure_circle_windows
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.infrastructure.reference_geometry import (
    PACKAGE_VERSION,
    UPSTREAM_REVISION,
    decode_reference_geometry,
)
from tests.reference.probe_public_examples import fetch_pinned_map


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference_dll", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    path = Path(__file__).with_name("2026-12-19-circle-window-examples.json")
    maps = {m["beatmap_id"]: m for m in json.loads(path.read_text(encoding="utf-8"))["examples"]}
    panels = [
        (1655981, "jump", "Black Rover · Extreme"),
        (1754777, "spaced_stream", "Sidetracked Day · Infinity Inside"),
        (2332088, "jump", "Kegare Naki Bara Juuji · Anguish"),
    ]
    fig, axes = plt.subplots(1, len(panels), figsize=(12, 4))
    fig.subplots_adjust(left=0.02, right=0.98, bottom=0.16, top=0.77, wspace=0.08)
    fig.suptitle("Первые пять кругов найденного участка", fontsize=18, y=0.97)
    colours = plt.get_cmap("viridis")([0.12, 0.30, 0.48, 0.65, 0.82])
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for ax, (bid, kind, title) in zip(axes, panels, strict=True):
            data = fetch_pinned_map(client, bid, maps[bid]["sha256"])
            beatmap = parse_osu(data)
            objects = decode_reference_geometry(data, beatmap, args.reference_dll)
            report = measure_circle_windows(
                beatmap,
                objects,
                upstream_revision=UPSTREAM_REVISION,
                package_version=PACKAGE_VERSION,
            )
            span = max((s for s in report.spans if s.candidate == kind), key=lambda s: s.note_count)
            points = [p for p in objects if span.start_ms <= p.time_ms <= span.end_ms][:5]
            if len(points) != 5 or any(p.kind != "circle" for p in points):
                raise ValueError("Selected figure interval differs from the measured circles")
            for a, b in pairwise(points):
                ax.plot([a.x, b.x], [a.y, b.y], color="#727780", lw=1, zorder=1)
            for i, (p, colour) in enumerate(zip(points, colours, strict=True), start=1):
                ax.add_patch(Circle((p.x, p.y), p.radius, facecolor="none", edgecolor=colour, lw=2))
                ax.text(
                    p.x,
                    p.y,
                    str(i),
                    ha="center",
                    va="center",
                    fontsize=8,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5},
                )
            ax.set(xlim=(-48, 560), ylim=(432, -48), aspect="equal", xticks=[], yticks=[])
            for spine in ax.spines.values():
                spine.set_color("#cdd0d5")
            ax.set_title(title, fontsize=11, loc="left")
            minute, seconds = divmod(span.start_ms / 1000, 60)
            label = "широкий стрим" if kind == "spaced_stream" else "серия джампов"
            ax.set_xlabel(f"{int(minute)}:{seconds:06.3f}  ·  {label}", fontsize=10)
    fig.text(
        0.02,
        0.05,
        "Одинаковый масштаб. Окружности показывают игровой радиус, "
        "линии соединяют центры в порядке нажатий.",
        fontsize=10,
    )
    fig.savefig(args.output, dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
