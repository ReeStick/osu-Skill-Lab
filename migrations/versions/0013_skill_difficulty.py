"""Store difficulty contribution independently of note coverage."""

import sqlalchemy as sa
from alembic import op

revision = "0013_skill_difficulty"
down_revision = "0012_main_skill_tags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ("difficulty_share", "aim_share", "speed_share"):
        op.add_column("map_skill_coverage", sa.Column(column, sa.Float(), nullable=True))
    op.add_column("segment_candidates", sa.Column("difficulty_share", sa.Float(), nullable=True))
    op.create_check_constraint(
        op.f("ck_map_skill_coverage_difficulty_shares"),
        "map_skill_coverage",
        "(difficulty_share IS NULL AND aim_share IS NULL AND speed_share IS NULL) OR "
        "(difficulty_share IS NOT NULL AND aim_share IS NOT NULL AND speed_share IS NOT NULL "
        "AND difficulty_share BETWEEN 0 AND 1 AND aim_share BETWEEN 0 AND 1 "
        "AND speed_share BETWEEN 0 AND 1 "
        "AND abs(difficulty_share - aim_share - speed_share) <= 1e-10)",
    )
    op.create_check_constraint(
        op.f("ck_segment_candidates_difficulty_share"),
        "segment_candidates",
        "difficulty_share IS NULL OR difficulty_share BETWEEN 0 AND 1",
    )
    op.create_index(
        "ix_map_skill_difficulty_rank",
        "map_skill_coverage",
        ["skill", "difficulty_share", "snapshot_id"],
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM segment_snapshots WHERE "
            "configuration->>'classification_version' = 'map-skill-coverage/3')"
        )
    ):
        raise RuntimeError("Cannot downgrade while difficulty attribution snapshots exist")
    op.drop_index("ix_map_skill_difficulty_rank", table_name="map_skill_coverage")
    op.drop_constraint(
        op.f("ck_segment_candidates_difficulty_share"), "segment_candidates", type_="check"
    )
    op.drop_constraint(
        op.f("ck_map_skill_coverage_difficulty_shares"), "map_skill_coverage", type_="check"
    )
    op.drop_column("segment_candidates", "difficulty_share")
    for column in ("speed_share", "aim_share", "difficulty_share"):
        op.drop_column("map_skill_coverage", column)
