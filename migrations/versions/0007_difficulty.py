"""Versioned difficulty snapshots.

Revision ID: 0007_difficulty
Revises: 0006_label_lab
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_difficulty"
down_revision: str | Sequence[str] | None = "0006_label_lab"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "difficulty_snapshots",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("input_id", sa.BigInteger(), nullable=False),
        sa.Column("identity_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("parser_version", sa.String(64), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("star_rating", sa.Float(), nullable=True),
        sa.Column("aim_difficulty", sa.Float(), nullable=True),
        sa.Column("speed_difficulty", sa.Float(), nullable=True),
        sa.Column("flashlight_difficulty", sa.Float(), nullable=True),
        sa.Column("slider_factor", sa.Float(), nullable=True),
        sa.Column("max_combo", sa.Integer(), nullable=True),
        sa.Column("elapsed_ms", sa.Float(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["input_id"], ["beatmap_inputs.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("identity_sha256"),
        sa.CheckConstraint("octet_length(identity_sha256) = 32", name="identity_length"),
        sa.CheckConstraint(
            "(status = 'complete' AND error_code IS NULL AND star_rating IS NOT NULL "
            "AND aim_difficulty IS NOT NULL AND speed_difficulty IS NOT NULL "
            "AND flashlight_difficulty IS NOT NULL AND slider_factor IS NOT NULL "
            "AND max_combo IS NOT NULL) OR "
            "(status IN ('failed', 'unsupported') AND error_code IS NOT NULL "
            "AND star_rating IS NULL AND aim_difficulty IS NULL AND speed_difficulty IS NULL "
            "AND flashlight_difficulty IS NULL AND slider_factor IS NULL AND max_combo IS NULL)",
            name="result_state",
        ),
    )
    op.create_index("ix_difficulty_snapshots_input_id", "difficulty_snapshots", ["input_id"])


def downgrade() -> None:
    op.drop_table("difficulty_snapshots")
