"""Store per-snapshot skill ranking evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0010_map_skills"
down_revision = "0009_segments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "map_skills",
        sa.Column("snapshot_id", sa.BigInteger(), primary_key=True),
        sa.Column("skill", sa.String(32), primary_key=True),
        *(
            sa.Column(n, sa.Integer(), nullable=False)
            for n in (
                "score",
                "evidence_ordinal",
                "covered_transitions",
                "sections",
                "longest_transitions",
            )
        ),
        *(
            sa.Column(n, sa.Float(), nullable=False)
            for n in ("coverage", "duration_ms", "peak_movement_mass")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id", "evidence_ordinal"],
            ["segment_candidates.snapshot_id", "segment_candidates.ordinal"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_map_skills_rank", "map_skills", ["skill", "score", "snapshot_id"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM map_skills)")):
        raise RuntimeError("Cannot downgrade with stored map skills")
    op.drop_table("map_skills")
