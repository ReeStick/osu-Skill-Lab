"""Whole-map classification from the union of qualifying pattern notes."""

from dataclasses import dataclass

from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan

VERSION = "map-skill-coverage/1"
MIN_NOTES = 5
TAG_THRESHOLD = 0.20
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
    skill: Kind
    covered_notes: int
    coverage: float
    sections: int
    longest_notes: int


def related_patterns(skill: Kind) -> tuple[Kind, ...]:
    return FAMILIES.get(skill, (skill,))


def summarize(spans: tuple[PatternSpan, ...], total_notes: int) -> list[SkillCoverage]:
    if total_notes < MIN_NOTES:
        return []
    result = []
    for skill in KINDS:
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
