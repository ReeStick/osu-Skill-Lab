"""Store the measured deviation from a common axis for Linear Jumps."""

import sqlalchemy as sa
from alembic import op

revision = "0014_linear_axis"
down_revision = "0013_skill_difficulty"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "segment_candidates",
        sa.Column("axis_deviation_deg", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM segment_candidates WHERE axis_deviation_deg IS NOT NULL)"
        )
    ):
        raise RuntimeError("Cannot downgrade while measured linear axis snapshots exist")
    op.drop_column("segment_candidates", "axis_deviation_deg")
