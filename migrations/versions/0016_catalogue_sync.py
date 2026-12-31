"""Register the data.ppy.sh source and persist catalogue sync progress."""

import sqlalchemy as sa
from alembic import op

revision = "0016_catalogue_sync"
down_revision = "0015_tag_predictions"
branch_labels = None
depends_on = None


def _providers(condition: str) -> None:
    for table in ("beatmap_sources", "analysis_batches"):
        op.drop_constraint(op.f(f"ck_{table}_known_provider"), table, type_="check")
        op.create_check_constraint("known_provider", table, condition)


def upgrade() -> None:
    _providers("provider IN ('hinamizawa', 'data.ppy.sh')")
    op.create_index("ix_analysis_jobs_beatmap_id", "analysis_jobs", ["beatmap_id"])
    op.create_table(
        "catalogue_sync",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("archive", sa.String(80), nullable=False),
        sa.Column("archive_sha256", sa.LargeBinary()),
        sa.Column("imported", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("ranked_cursor", sa.DateTime(timezone=True)),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.Column("issue", sa.String(64)),
    )


def downgrade() -> None:
    # Let the old constraints reject downgrade if it would orphan archive records.
    _providers("provider = 'hinamizawa'")
    op.drop_index("ix_analysis_jobs_beatmap_id", table_name="analysis_jobs")
    op.drop_table("catalogue_sync")
