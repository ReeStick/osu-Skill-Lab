"""Persist compact local windows and versioned research candidate spans.

Revision ID: 0009_segments
Revises: 0008_official_performance
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009_segments"
down_revision: str | Sequence[str] | None = "0008_official_performance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "segment_snapshots",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "input_id",
            sa.BigInteger(),
            sa.ForeignKey("beatmap_inputs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("identity_sha256", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("configuration_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("parser_version", sa.String(64), nullable=False),
        sa.Column("configuration", JSONB, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("elapsed_ms", sa.Float(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        *[
            sa.Column(name, sa.Integer())
            for name in (
                "total_map_objects",
                "examined_circle_transitions",
                "eligible_circle_transitions",
                "examined_slider_transitions",
                "eligible_slider_transitions",
            )
        ],
        sa.CheckConstraint(
            "octet_length(identity_sha256) = 32 AND octet_length(configuration_sha256) = 32",
            name="hash_lengths",
        ),
        sa.CheckConstraint(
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
    op.create_index("ix_segment_snapshots_input_id", "segment_snapshots", ["input_id"])
    op.create_table(
        "segment_windows",
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            sa.ForeignKey("segment_snapshots.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("partial_window", sa.Boolean(), nullable=False),
        *[sa.Column(name, sa.Integer()) for name in ("first_object_index", "last_object_index")],
        *[
            sa.Column(name, sa.Integer(), nullable=False)
            for name in (
                "note_count",
                "circle_count",
                "slider_count",
                "transition_count",
            )
        ],
        *[
            sa.Column(name, sa.Float(), nullable=False)
            for name in (
                "start_ms",
                "end_ms",
                "target_onsets_per_second",
                "occupied_ms",
                "complete_slider_distance_sum_radii",
                "peak_onset_mass",
                "peak_movement_mass_radii",
            )
        ],
        *[
            sa.Column(name, sa.Float())
            for name in (
                "median_interval_ms",
                "median_head_spacing_radii",
                "p90_head_spacing_radii",
                "median_tail_spacing_radii",
                "median_tail_gap_ms",
                "median_absolute_turn_deg",
                "median_visible_heads",
                "p90_overlapping_slider_traces",
            )
        ],
        sa.CheckConstraint("end_ms > start_ms", name="bounds"),
    )
    op.create_table(
        "segment_candidates",
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            sa.ForeignKey("segment_snapshots.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("candidate", sa.String(32), nullable=False),
        *[
            sa.Column(name, sa.Integer(), nullable=False)
            for name in (
                "start_index",
                "end_index",
                "note_count",
                "nearby_interval_count",
            )
        ],
        *[
            sa.Column(name, sa.Float(), nullable=False)
            for name in (
                "start_ms",
                "end_ms",
                "transitions_per_second",
                "median_interval_ms",
                "median_head_spacing_radii",
                "median_tail_spacing_radii",
                "median_tail_gap_ms",
            )
        ],
        *[
            sa.Column(name, sa.Float())
            for name in (
                "nearby_interval_median_ms",
                "interval_ratio_to_nearby",
                "median_absolute_turn_deg",
                "cut_target_ms",
                "cut_spacing_ratio",
            )
        ],
        sa.CheckConstraint("end_ms > start_ms AND end_index > start_index", name="bounds"),
    )
    op.create_index("ix_segment_candidates_candidate", "segment_candidates", ["candidate"])


def downgrade() -> None:
    # Keep versioned measurements recoverable when rolling application code back.
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM segment_snapshots)")):
        raise RuntimeError("Cannot downgrade with stored segment snapshots")
    op.drop_table("segment_candidates")
    op.drop_table("segment_windows")
    op.drop_table("segment_snapshots")
