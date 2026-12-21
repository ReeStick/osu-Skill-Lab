"""Compact, typed measurements and separately defined pattern evidence."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from osu_skill_lab.analysis.gameplay_segments import GameplaySegment
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.analysis.skill_difficulty import SkillDifficulty


@dataclass(frozen=True, slots=True)
class WindowValues:
    start_ms: float
    end_ms: float
    partial_window: bool
    first_object_index: int | None
    last_object_index: int | None
    note_count: int
    circle_count: int
    slider_count: int
    transition_count: int
    target_onsets_per_second: float
    median_interval_ms: float | None
    median_head_spacing_radii: float | None
    p90_head_spacing_radii: float | None
    median_tail_spacing_radii: float | None
    median_tail_gap_ms: float | None
    median_absolute_turn_deg: float | None
    occupied_ms: float
    complete_slider_distance_sum_radii: float
    peak_onset_mass: float
    peak_movement_mass_radii: float
    median_visible_heads: float | None
    p90_overlapping_slider_traces: float | None

    @classmethod
    def from_segment(cls, segment: GameplaySegment) -> "WindowValues":
        summary = segment.summary
        visual = segment.visual_summary
        return cls(
            segment.time_range.start_ms,
            segment.time_range.end_ms,
            segment.partial_window,
            segment.first_object_index,
            segment.last_object_index,
            summary.total_circles + summary.total_sliders,
            summary.total_circles,
            summary.total_sliders,
            summary.total_transitions,
            segment.target_onsets_per_second,
            summary.positive_onset_intervals_ms.median,
            summary.head_spacing_radii.median,
            summary.head_spacing_radii.p90,
            summary.tail_spacing_radii.median,
            summary.tail_gap_ms.median,
            summary.absolute_circle_turn_deg.median,
            segment.occupied_ms,
            segment.complete_slider_distance_sum_radii,
            segment.peak_onset_mass,
            segment.peak_movement_mass_radii,
            visual.visible_other_heads.median if visual else None,
            visual.overlapping_slider_traces.p90 if visual else None,
        )


@dataclass(frozen=True, slots=True)
class SegmentMetadata:
    identity_sha256: str
    parser_version: str
    configuration: dict[str, object]
    status: Literal["complete", "failed"]
    error_code: str | None
    elapsed_ms: float
    computed_at: datetime
    # None on failure; complete empty input has zero counters and rows.
    total_map_objects: int | None
    examined_circle_transitions: int | None
    eligible_circle_transitions: int | None
    examined_slider_transitions: int | None
    eligible_slider_transitions: int | None


@dataclass(frozen=True, slots=True)
class SegmentSnapshot(SegmentMetadata):
    windows: tuple[WindowValues, ...] = ()
    candidates: tuple[PatternSpan, ...] = ()
    difficulty_shares: tuple[SkillDifficulty, ...] = ()
