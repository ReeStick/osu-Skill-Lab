from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, inspect
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def exercise_migrations(connection: Connection) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    head = ScriptDirectory.from_config(config).get_current_head()
    assert head is not None
    command.upgrade(config, "head")
    assert MigrationContext.configure(connection).get_current_revision() == head
    command.upgrade(config, "head")
    assert MigrationContext.configure(connection).get_current_revision() == head
    command.check(config)
    command.downgrade(config, "base")
    assert MigrationContext.configure(connection).get_current_revision() is None
    assert inspect(connection).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    assert MigrationContext.configure(connection).get_current_revision() == head
    assert sorted(inspect(connection).get_table_names()) == [
        "alembic_version",
        "analysis_batches",
        "analysis_jobs",
        "analysis_results",
        "beatmap_inputs",
        "beatmap_sources",
        "catalogue_sync",
        "difficulty_snapshots",
        "lab_label_events",
        "lab_model_examples",
        "lab_models",
        "lab_rules",
        "lab_tags",
        "map_skill_coverage",
        "map_skills",
        "mattern_accounts",
        "mattern_oauth_states",
        "mattern_processing",
        "mattern_sessions",
        "osu_beatmap_matches",
        "performance_snapshots",
        "provider_budgets",
        "segment_candidates",
        "segment_snapshots",
        "segment_windows",
        "tag_predictions",
    ]


async def test_upgrade_check_downgrade_and_repeat(schema_engine: AsyncEngine) -> None:
    async with schema_engine.begin() as connection:
        await connection.run_sync(exercise_migrations)
