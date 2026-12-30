"""Versioned whole-map classifier results."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0015_tag_predictions"
down_revision = "0014_linear_axis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tag_predictions",
        sa.Column(
            "analysis_id", sa.BigInteger(), sa.ForeignKey("analysis_results.id"), primary_key=True
        ),
        sa.Column("model_id", sa.String(64), primary_key=True),
        sa.Column("tags", ARRAY(sa.String(64)), nullable=False),
        sa.Column("scores", ARRAY(sa.Float()), nullable=False),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("cardinality(tags) = cardinality(scores)", name="aligned_scores"),
    )
    op.create_index("ix_tag_predictions_tags", "tag_predictions", ["tags"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_table("tag_predictions")
