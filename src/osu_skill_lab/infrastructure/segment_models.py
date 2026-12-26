from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from osu_skill_lab.infrastructure.database import Base


class SegmentResult(Base):
    __tablename__ = "segment_snapshots"
    __table_args__ = (
        CheckConstraint(
            "octet_length(identity_sha256) = 32 AND octet_length(configuration_sha256) = 32",
            name="hash_lengths",
        ),
        CheckConstraint(
            "(status = 'complete' AND error_code IS NULL AND total_map_objects IS NOT NULL "
            "AND examined_circle_transitions IS NOT NULL "
            "AND eligible_circle_transitions IS NOT NULL "
            "AND examined_slider_transitions IS NOT NULL "
            "AND eligible_slider_transitions IS NOT NULL) "
            "OR (status = 'failed' AND error_code IS NOT NULL AND total_map_objects IS NULL "
            "AND examined_circle_transitions IS NULL AND eligible_circle_transitions IS NULL "
            "AND examined_slider_transitions IS NULL AND eligible_slider_transitions IS NULL)",
            name="result_state",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    input_id: Mapped[int] = mapped_column(
        ForeignKey("beatmap_inputs.id", ondelete="RESTRICT"), index=True
    )
    identity_sha256: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    configuration_sha256: Mapped[bytes] = mapped_column(LargeBinary)
    parser_version: Mapped[str] = mapped_column(String(64))
    configuration: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(64))
    elapsed_ms: Mapped[float] = mapped_column(Float)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    total_map_objects: Mapped[int | None] = mapped_column(Integer)
    examined_circle_transitions: Mapped[int | None] = mapped_column(Integer)
    eligible_circle_transitions: Mapped[int | None] = mapped_column(Integer)
    examined_slider_transitions: Mapped[int | None] = mapped_column(Integer)
    eligible_slider_transitions: Mapped[int | None] = mapped_column(Integer)


class MapSkill(Base):
    __tablename__ = "map_skills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["snapshot_id", "evidence_ordinal"],
            ["segment_candidates.snapshot_id", "segment_candidates.ordinal"],
            ondelete="CASCADE",
        ),
        Index("ix_map_skills_rank", "skill", "score", "snapshot_id"),
    )
    snapshot_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    skill: Mapped[str] = mapped_column(String(32), primary_key=True)
    score: Mapped[int] = mapped_column(Integer)
    evidence_ordinal: Mapped[int] = mapped_column(Integer)
    covered_transitions: Mapped[int] = mapped_column(Integer)
    coverage: Mapped[float] = mapped_column(Float)
    duration_ms: Mapped[float] = mapped_column(Float)
    sections: Mapped[int] = mapped_column(Integer)
    longest_transitions: Mapped[int] = mapped_column(Integer)
    peak_movement_mass: Mapped[float] = mapped_column(Float)


class MapSkillCoverage(Base):
    __tablename__ = "map_skill_coverage"
    __table_args__ = (
        Index("ix_map_skill_coverage_rank", "skill", "coverage", "snapshot_id"),
        Index("ix_map_skill_difficulty_rank", "skill", "difficulty_share", "snapshot_id"),
        CheckConstraint(
            "(difficulty_share IS NULL AND aim_share IS NULL AND speed_share IS NULL) OR "
            "(difficulty_share IS NOT NULL AND aim_share IS NOT NULL AND speed_share IS NOT NULL "
            "AND difficulty_share BETWEEN 0 AND 1 AND aim_share BETWEEN 0 AND 1 "
            "AND speed_share BETWEEN 0 AND 1 "
            "AND abs(difficulty_share - aim_share - speed_share) <= 1e-10)",
            name="difficulty_shares",
        ),
    )

    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("segment_snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    skill: Mapped[str] = mapped_column(String(32), primary_key=True)
    covered_notes: Mapped[int] = mapped_column(Integer)
    coverage: Mapped[float] = mapped_column(Float)
    sections: Mapped[int] = mapped_column(Integer)
    longest_notes: Mapped[int] = mapped_column(Integer)
    is_main: Mapped[bool] = mapped_column(server_default=false())
    difficulty_share: Mapped[float | None] = mapped_column(Float)
    aim_share: Mapped[float | None] = mapped_column(Float)
    speed_share: Mapped[float | None] = mapped_column(Float)


class SegmentWindow(Base):
    __tablename__ = "segment_windows"
    __table_args__ = (CheckConstraint("end_ms > start_ms", name="bounds"),)

    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("segment_snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_ms: Mapped[float] = mapped_column(Float)
    end_ms: Mapped[float] = mapped_column(Float)
    partial_window: Mapped[bool]
    first_object_index: Mapped[int | None] = mapped_column(Integer)
    last_object_index: Mapped[int | None] = mapped_column(Integer)
    note_count: Mapped[int] = mapped_column(Integer)
    circle_count: Mapped[int] = mapped_column(Integer)
    slider_count: Mapped[int] = mapped_column(Integer)
    transition_count: Mapped[int] = mapped_column(Integer)
    target_onsets_per_second: Mapped[float] = mapped_column(Float)
    median_interval_ms: Mapped[float | None] = mapped_column(Float)
    median_head_spacing_radii: Mapped[float | None] = mapped_column(Float)
    p90_head_spacing_radii: Mapped[float | None] = mapped_column(Float)
    median_tail_spacing_radii: Mapped[float | None] = mapped_column(Float)
    median_tail_gap_ms: Mapped[float | None] = mapped_column(Float)
    median_absolute_turn_deg: Mapped[float | None] = mapped_column(Float)
    occupied_ms: Mapped[float] = mapped_column(Float)
    complete_slider_distance_sum_radii: Mapped[float] = mapped_column(Float)
    peak_onset_mass: Mapped[float] = mapped_column(Float)
    peak_movement_mass_radii: Mapped[float] = mapped_column(Float)
    median_visible_heads: Mapped[float | None] = mapped_column(Float)
    p90_overlapping_slider_traces: Mapped[float | None] = mapped_column(Float)


class SegmentCandidate(Base):
    __tablename__ = "segment_candidates"
    __table_args__ = (
        CheckConstraint("end_ms > start_ms AND end_index > start_index", name="bounds"),
        CheckConstraint(
            "difficulty_share IS NULL OR difficulty_share BETWEEN 0 AND 1", name="difficulty_share"
        ),
    )

    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("segment_snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate: Mapped[str] = mapped_column(String(32), index=True)
    start_index: Mapped[int] = mapped_column(Integer)
    end_index: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[float] = mapped_column(Float)
    end_ms: Mapped[float] = mapped_column(Float)
    note_count: Mapped[int] = mapped_column(Integer)
    transitions_per_second: Mapped[float] = mapped_column(Float)
    median_interval_ms: Mapped[float] = mapped_column(Float)
    nearby_interval_median_ms: Mapped[float | None] = mapped_column(Float)
    interval_ratio_to_nearby: Mapped[float | None] = mapped_column(Float)
    nearby_interval_count: Mapped[int] = mapped_column(Integer)
    median_head_spacing_radii: Mapped[float] = mapped_column(Float)
    median_tail_spacing_radii: Mapped[float] = mapped_column(Float)
    median_tail_gap_ms: Mapped[float] = mapped_column(Float)
    median_absolute_turn_deg: Mapped[float | None] = mapped_column(Float)
    cut_target_ms: Mapped[float | None] = mapped_column(Float)
    cut_spacing_ratio: Mapped[float | None] = mapped_column(Float)
    difficulty_share: Mapped[float | None] = mapped_column(Float)
    axis_deviation_deg: Mapped[float | None] = mapped_column(Float)
