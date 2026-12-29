"""Persist version-specific main skill membership."""

import sqlalchemy as sa
from alembic import op

revision = "0012_main_skill_tags"
down_revision = "0011_map_skill_coverage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "map_skill_coverage",
        sa.Column("is_main", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        """
        UPDATE map_skill_coverage AS coverage
        SET is_main = coverage.coverage >= (snapshot.configuration->>'tag_threshold')::float
        FROM segment_snapshots AS snapshot
        WHERE coverage.snapshot_id = snapshot.id
          AND snapshot.configuration->>'classification_version' = 'map-skill-coverage/1'
          AND snapshot.configuration->>'tag_threshold' IS NOT NULL
        """
    )
    # A downgrade and subsequent upgrade may encounter already-created v2
    # snapshots. Reconstruct membership using their stored registry and counts.
    op.execute(
        """
        WITH measured AS (
            SELECT c.snapshot_id, c.skill, c.covered_notes,
                   round(c.covered_notes / NULLIF(c.coverage, 0)) AS total_notes,
                   s.configuration->'skills'->c.skill->>'group' AS skill_group,
                   s.configuration->'skills'->c.skill->>'parent' AS parent
            FROM map_skill_coverage AS c
            JOIN segment_snapshots AS s ON s.id = c.snapshot_id
            WHERE s.configuration->>'classification_version' = 'map-skill-coverage/2'
              AND s.configuration->'skills' ? c.skill
        ), ranked AS (
            SELECT measured.*,
                   max(covered_notes) OVER (
                       PARTITION BY snapshot_id, skill_group, parent
                   ) AS leader
            FROM measured
        ), eligible AS (
            SELECT ranked.*,
                   10 * covered_notes >= total_notes
                   AND 10 * (leader - covered_notes) <= total_notes AS qualifies
            FROM ranked
        )
        UPDATE map_skill_coverage AS c
        SET is_main = TRUE
        FROM eligible AS e
        WHERE c.snapshot_id = e.snapshot_id AND c.skill = e.skill
          AND e.qualifies
          AND (e.parent IS NULL OR EXISTS (
              SELECT 1 FROM eligible AS p
              WHERE p.snapshot_id = e.snapshot_id AND p.skill = e.parent
                AND p.parent IS NULL AND p.skill_group = e.skill_group AND p.qualifies
          ))
        """
    )


def downgrade() -> None:
    op.drop_column("map_skill_coverage", "is_main")
