"""Whole-map classification from the union of qualifying pattern notes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan

LEGACY_VERSION = "map-skill-coverage/1"
NOTE_VERSION = "map-skill-coverage/2"
VERSION = "map-skill-coverage/3"
MIN_NOTES = 5
LEGACY_THRESHOLD = 0.20
MIN_PERCENT = 10
LEADER_GAP_PERCENT = 10
FAMILIES: dict[Kind, tuple[Kind, ...]] = {
    "jump": ("jump", "linear_jump", "slider_jump"),
    "stream": ("stream", "spaced_stream", "cutstream"),
    "burst": ("burst", "spaced_burst"),
}
KINDS: tuple[Kind, ...] = (
    "jump",
    "linear_jump",
    "slider_jump",
    "stream",
    "spaced_stream",
    "cutstream",
    "burst",
    "spaced_burst",
)


@dataclass(frozen=True, slots=True)
class SkillCoverage:
    skill: str
    covered_notes: int
    coverage: float
    sections: int
    longest_notes: int


@dataclass(frozen=True, slots=True)
class SkillDefinition:
    group: Literal["pattern", "ability"]
    parent: str | None = None


SKILLS: dict[str, SkillDefinition] = {
    kind: SkillDefinition("pattern", None if kind == family else family)
    for family, members in FAMILIES.items()
    for kind in members
}


def main_skills(
    coverage: Sequence[SkillCoverage],
    total_notes: int,
    definitions: Mapping[str, SkillDefinition] = SKILLS,
) -> set[str]:
    """Choose leaders independently within each group and each selected parent's children."""
    if total_notes < MIN_NOTES:
        return set()
    counts = {row.skill: 100 * row.covered_notes for row in coverage}
    return select_leaders(
        counts, MIN_PERCENT * total_notes, LEADER_GAP_PERCENT * total_notes, definitions
    )


def select_leaders(
    scores: Mapping[str, float],
    minimum: float,
    gap: float,
    definitions: Mapping[str, SkillDefinition] = SKILLS,
) -> set[str]:
    # Allow floating-point roundoff at inclusive boundaries only.
    def leaders(keys: Sequence[str]) -> set[str]:
        maximum = max((scores.get(key, 0) for key in keys), default=0)
        return {
            key
            for key in keys
            if scores.get(key, 0) >= minimum - 1e-12 and maximum - scores.get(key, 0) <= gap + 1e-12
        }

    result: set[str] = set()
    for group in ("pattern", "ability"):
        parents = leaders(
            [
                key
                for key, definition in definitions.items()
                if definition.group == group and definition.parent is None
            ]
        )
        result.update(parents)
        for parent in parents:
            result.update(
                leaders(
                    [
                        key
                        for key, definition in definitions.items()
                        if definition.group == group and definition.parent == parent
                    ]
                )
            )
    return result


def related_patterns(skill: Kind) -> tuple[Kind, ...]:
    return FAMILIES.get(skill, (skill,))


def merged_intervals(spans: tuple[PatternSpan, ...], skill: Kind) -> list[tuple[int, int]]:
    intervals = sorted(
        (span.start_index, span.end_index)
        for span in spans
        if span.candidate in related_patterns(skill) and span.note_count >= MIN_NOTES
    )
    merged: list[tuple[int, int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def summarize(spans: tuple[PatternSpan, ...], total_notes: int) -> list[SkillCoverage]:
    if total_notes < MIN_NOTES:
        return []
    result = []
    for skill in KINDS:
        merged = merged_intervals(spans, skill)
        if not merged:
            continue
        count = sum(end - start + 1 for start, end in merged)
        if count > total_notes:
            raise ValueError("Skill coverage exceeds the number of playable notes")
        result.append(
            SkillCoverage(
                skill,
                count,
                count / total_notes,
                len(merged),
                max(end - start + 1 for start, end in merged),
            )
        )
    return result
