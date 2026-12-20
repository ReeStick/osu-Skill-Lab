"""Experimental difficulty ranking from disjoint runs of supported transitions."""

from collections import defaultdict
from dataclasses import dataclass
from math import log2

from osu_skill_lab.analysis.catalogue_segments import SegmentSnapshot
from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan

VERSION = "map-skill-ranking/1"


@dataclass(frozen=True)
class SkillSummary:
    skill: Kind
    covered_transitions: int
    coverage: float
    duration_ms: float
    sections: int
    longest_transitions: int
    peak_movement_mass: float
    score: int
    evidence_ordinal: int


def summarize_skills(snapshot: SegmentSnapshot) -> list[SkillSummary]:
    if not snapshot.total_map_objects or snapshot.total_map_objects < 2:
        return []
    by_kind: dict[Kind, list[tuple[int, PatternSpan]]] = defaultdict(list)
    for i, span in enumerate(snapshot.candidates):
        by_kind[span.candidate].append((i, span))
        if span.candidate == "linear_jump":
            by_kind["jump"].append((i, span))
    result = []
    for skill, members in by_kind.items():
        groups: list[list[tuple[int, PatternSpan]]] = []
        end = -1
        for item in members:
            if not groups or item[1].start_index > end:
                groups.append([])
            groups[-1].append(item)
            end = max(end, item[1].end_index)
        if skill == "slider_jump":
            groups = [g for g in groups if len(g) >= 2]
        if not groups:
            continue
        lengths = [max(p.end_index for _, p in g) - g[0][1].start_index for g in groups]
        longest = max(lengths)
        best = groups[lengths.index(longest)]
        evidence = max(best, key=lambda item: item[1].note_count)[0]
        intervals = [(g[0][1].start_ms, max(p.end_ms for _, p in g)) for g in groups]
        # Windows and intervals are both in file-time order.
        j = 0
        peak = 0.0
        for w in snapshot.windows:
            while j < len(intervals) and intervals[j][1] <= w.start_ms:
                j += 1
            if j < len(intervals) and intervals[j][0] < w.end_ms:
                peak = max(peak, w.peak_movement_mass_radii)
        coverage = sum(lengths) / (snapshot.total_map_objects - 1)
        score = round(
            1_000_000
            * coverage
            * (1 + min(log2(1 + longest), 8) / 16)
            * (1 + min(log2(1 + len(groups)), 6) / 24)
        )
        result.append(
            SkillSummary(
                skill,
                sum(lengths),
                coverage,
                sum(b - a for a, b in intervals),
                len(groups),
                longest,
                peak,
                score,
                evidence,
            )
        )
    return result
