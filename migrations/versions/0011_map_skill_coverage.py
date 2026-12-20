"""Map-level note coverage for automatic skill tags."""

import sqlalchemy as sa
from alembic import op

revision = "0011_map_skill_coverage"
down_revision = "0010_map_skills"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "map_skill_coverage",
        sa.Column("snapshot_id", sa.BigInteger(), nullable=False),
        sa.Column("skill", sa.String(32), nullable=False),
        sa.Column("covered_notes", sa.Integer(), nullable=False),
        sa.Column("coverage", sa.Float(), nullable=False),
        sa.Column("sections", sa.Integer(), nullable=False),
        sa.Column("longest_notes", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["segment_snapshots.id"],
            ondelete="CASCADE",
            name=op.f("fk_map_skill_coverage_snapshot_id_segment_snapshots"),
        ),
        sa.PrimaryKeyConstraint("snapshot_id", "skill", name=op.f("pk_map_skill_coverage")),
    )
    op.create_index(
        "ix_map_skill_coverage_rank", "map_skill_coverage", ["skill", "coverage", "snapshot_id"]
    )


def downgrade() -> None:
    op.drop_table("map_skill_coverage")
