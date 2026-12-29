import os
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.performance import ScoreScenario
from osu_skill_lab.application.official_storage import persist_official
from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.official_engine import calculate_official
from osu_skill_lab.infrastructure.performance_models import PerformanceResult
from tests.unit.test_difficulty import fixture

pytestmark = pytest.mark.integration


async def test_official_and_performance_preserve_history(migrated_engine: AsyncEngine) -> None:
    path = os.getenv("OSU_CURRENT_REFERENCE_DLL")
    if not path:
        pytest.skip("Set OSU_CURRENT_REFERENCE_DLL for official persisted results")
    dotnet = os.getenv("OSU_CURRENT_DOTNET", "dotnet")
    data = fixture("jumps")
    parsed = parse_osu(data)
    first = prepare_analysis(data, include_difficulty=True)
    assert isinstance(first, PreparedAnalysis)
    assert first.engine_difficulty is not None
    full = calculate_official(data, parsed, Path(path), dotnet=dotnet, perfect_score=True)
    second = calculate_official(
        data, parsed, Path(path), dotnet=dotnet, score=ScoreScenario(11, 1, 0, 0, 12, 0, 0, 0)
    )
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)
    async with sessions() as session, session.begin():
        old = await save_analysis(session, first)
    async with sessions() as session, session.begin():
        a = await persist_official(session, first, full.difficulty, full.performance)
    async with sessions() as session, session.begin():
        again = await persist_official(session, first, full.difficulty, full.performance)
        b = await persist_official(session, first, second.difficulty, second.performance)
        assert a == again
        assert a.analysis_id == b.analysis_id == old.record.id
        assert a.performance_id != b.performance_id
        found = await save_analysis(session, first)
        assert found.record.difficulty_snapshots == (first.engine_difficulty, full.difficulty)
        rows = (
            await session.scalars(select(PerformanceResult).order_by(PerformanceResult.id))
        ).all()
        assert len(rows) == 2 and rows[0].difficulty_id == rows[1].difficulty_id
        assert rows[0].reading_pp > 0 and rows[0].accuracy > rows[1].accuracy
