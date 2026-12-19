"""Extend difficulty capabilities and persist distinct score contexts.

Revision ID: 0008_official_performance
Revises: 0007_difficulty
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_official_performance"
down_revision: str | Sequence[str] | None = "0007_difficulty"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATE = (
    "(status = 'complete' AND error_code IS NULL AND star_rating IS NOT NULL "
    "AND aim_difficulty IS NOT NULL AND speed_difficulty IS NOT NULL "
    "AND flashlight_difficulty IS NOT NULL AND slider_factor IS NOT NULL "
    "AND max_combo IS NOT NULL) OR "
    "(status IN ('failed', 'unsupported') AND error_code IS NOT NULL "
    "AND star_rating IS NULL AND aim_difficulty IS NULL AND speed_difficulty IS NULL "
    "AND flashlight_difficulty IS NULL AND slider_factor IS NULL AND max_combo IS NULL)"
)
NEW_STATE = OLD_STATE.replace(
    "AND flashlight_difficulty IS NOT NULL",
    "AND (flashlight_difficulty IS NOT NULL "
    "OR configuration->>'schema_version' = 'osu-difficulty/2')",
)


def upgrade() -> None:
    op.add_column(
        "difficulty_snapshots", sa.Column("reading_difficulty", sa.Float(), nullable=True)
    )
    op.drop_constraint(
        op.f("ck_difficulty_snapshots_result_state"), "difficulty_snapshots", type_="check"
    )
    op.create_check_constraint("result_state", "difficulty_snapshots", NEW_STATE)
    op.create_check_constraint(
        "reading_state",
        "difficulty_snapshots",
        "(status = 'complete' AND configuration->>'reading_supported' = 'true' "
        "AND reading_difficulty IS NOT NULL) OR "
        "(NOT (status = 'complete' AND configuration->>'reading_supported' = 'true') "
        "AND reading_difficulty IS NULL)",
    )
    op.create_table(
        "performance_snapshots",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("difficulty_id", sa.BigInteger(), nullable=False),
        sa.Column("identity_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("schema_version", sa.String(64), nullable=False),
        *[
            sa.Column(name, sa.Integer(), nullable=False)
            for name in (
                "great",
                "ok",
                "meh",
                "miss",
                "max_combo",
                "large_tick_hit",
                "large_tick_miss",
                "slider_tail_hit",
                "maximum_great",
                "maximum_large_ticks",
                "maximum_slider_tails",
            )
        ],
        *[
            sa.Column(name, sa.Float(), nullable=False)
            for name in (
                "accuracy",
                "total_pp",
                "aim_pp",
                "speed_pp",
                "accuracy_pp",
                "flashlight_pp",
                "reading_pp",
                "effective_miss_count",
            )
        ],
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["difficulty_id"], ["difficulty_snapshots.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("identity_sha256"),
        sa.CheckConstraint("octet_length(identity_sha256) = 32", name="identity_length"),
        sa.CheckConstraint(
            "great >= 0 AND ok >= 0 AND meh >= 0 AND miss >= 0 AND max_combo >= 0 "
            "AND large_tick_hit >= 0 AND large_tick_miss >= 0 AND slider_tail_hit >= 0 "
            "AND great::bigint + ok + meh + miss = maximum_great "
            "AND large_tick_hit::bigint + large_tick_miss = maximum_large_ticks "
            "AND slider_tail_hit <= maximum_slider_tails AND accuracy BETWEEN 0 AND 1",
            name="score_context",
        ),
    )
    op.create_index(
        "ix_performance_snapshots_difficulty_id", "performance_snapshots", ["difficulty_id"]
    )


def downgrade() -> None:
    if not op.get_context().as_sql:
        count = op.get_bind().scalar(
            sa.text(
                "SELECT count(*) FROM difficulty_snapshots "
                "WHERE configuration->>'schema_version' = 'osu-difficulty/2'"
            )
        )
        if count:
            raise RuntimeError("Cannot downgrade while official v2 snapshots exist")
    op.drop_table("performance_snapshots")
    op.drop_constraint(
        op.f("ck_difficulty_snapshots_reading_state"), "difficulty_snapshots", type_="check"
    )
    op.drop_constraint(
        op.f("ck_difficulty_snapshots_result_state"), "difficulty_snapshots", type_="check"
    )
    op.create_check_constraint("result_state", "difficulty_snapshots", OLD_STATE)
    op.drop_column("difficulty_snapshots", "reading_difficulty")
