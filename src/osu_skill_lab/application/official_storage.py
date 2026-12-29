"""Explicit persistence of a locally computed official snapshot and score scenario."""

from dataclasses import dataclass, replace

from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.difficulty import DifficultySnapshot
from osu_skill_lab.analysis.performance import PerformanceSnapshot
from osu_skill_lab.application.preparation import PreparedAnalysis
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.performance_repository import save_performance


@dataclass(frozen=True, slots=True)
class StoredOfficial:
    analysis_id: int
    difficulty_identity_sha256: str
    performance_id: int | None


async def persist_official(
    session: AsyncSession,
    prepared: PreparedAnalysis,
    difficulty: DifficultySnapshot,
    performance: PerformanceSnapshot | None,
) -> StoredOfficial:
    if (
        performance is not None
        and performance.difficulty_identity_sha256 != difficulty.identity_sha256
    ):
        raise ValueError("Performance belongs to a different difficulty calculation")
    outcome = await save_analysis(session, replace(prepared, engine_difficulty=difficulty))
    performance_id = (
        await save_performance(session, performance) if performance is not None else None
    )
    return StoredOfficial(outcome.record.id, difficulty.identity_sha256, performance_id)
