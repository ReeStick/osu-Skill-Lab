"""Persist Mattern accounts, OAuth sessions and processing controls."""

import sqlalchemy as sa
from alembic import op

revision = "0018_mattern_accounts"
down_revision = "0017_sync_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mattern_accounts",
        sa.Column("osu_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("username", sa.String(128), nullable=False),
        sa.Column("avatar_url", sa.String(1024), nullable=False),
        sa.Column("admin", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_table(
        "mattern_sessions",
        sa.Column("digest", sa.LargeBinary(), primary_key=True),
        sa.Column(
            "osu_id",
            sa.BigInteger(),
            sa.ForeignKey("mattern_accounts.osu_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mattern_sessions_osu_id", "mattern_sessions", ["osu_id"])
    op.create_index("ix_mattern_sessions_expires_at", "mattern_sessions", ["expires_at"])
    op.create_table(
        "mattern_oauth_states",
        sa.Column("digest", sa.LargeBinary(), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mattern_oauth_states_expires_at", "mattern_oauth_states", ["expires_at"])
    op.create_table(
        "mattern_processing",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("latest_archive", sa.String(80)),
        sa.Column("scan_at", sa.DateTime(timezone=True)),
        sa.Column("scan_issue", sa.String(64)),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.execute("INSERT INTO mattern_processing (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("mattern_processing")
    op.drop_table("mattern_oauth_states")
    op.drop_table("mattern_sessions")
    op.drop_table("mattern_accounts")
