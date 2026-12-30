"""Associate the archive checkpoint with the pipeline which produced it."""

import sqlalchemy as sa
from alembic import op

revision = "0017_sync_pipeline"
down_revision = "0016_catalogue_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("catalogue_sync", sa.Column("pipeline", sa.String(196)))
    op.execute("""
        UPDATE catalogue_sync SET pipeline = (
            SELECT algorithm_version || ':' || parser_version || ':' ||
                   encode(configuration_sha256, 'hex')
            FROM analysis_batches WHERE provider = 'data.ppy.sh'
            ORDER BY created_at DESC LIMIT 1
        )
    """)


def downgrade() -> None:
    op.drop_column("catalogue_sync", "pipeline")
