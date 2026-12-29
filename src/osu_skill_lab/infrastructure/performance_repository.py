from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.performance import (
    PERFORMANCE_VERSION,
    PerformanceSnapshot,
    performance_identity,
)
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult
from osu_skill_lab.infrastructure.performance_models import PerformanceResult


async def save_performance(session: AsyncSession, snapshot: PerformanceSnapshot) -> int:
    if (
        snapshot.schema_version != PERFORMANCE_VERSION
        or snapshot.identity_sha256
        != performance_identity(snapshot.difficulty_identity_sha256, snapshot.scenario)
    ):
        raise ValueError("Performance identity mismatch")
    difficulty = await session.scalar(
        select(DifficultyResult).where(
            DifficultyResult.identity_sha256 == bytes.fromhex(snapshot.difficulty_identity_sha256),
            DifficultyResult.status == "complete",
        )
    )
    if (
        difficulty is None
        or difficulty.max_combo is None
        or snapshot.scenario.max_combo > difficulty.max_combo
        or difficulty.configuration.get("schema_version") != "osu-difficulty/2"
    ):
        raise ValueError("Compatible difficulty snapshot required")
    identity = bytes.fromhex(snapshot.identity_sha256)
    result_id = await session.scalar(
        insert(PerformanceResult)
        .values(
            difficulty_id=difficulty.id,
            identity_sha256=identity,
            schema_version=snapshot.schema_version,
            accuracy=snapshot.accuracy,
            maximum_great=snapshot.maximum_great,
            maximum_large_ticks=snapshot.maximum_large_ticks,
            maximum_slider_tails=snapshot.maximum_slider_tails,
            computed_at=snapshot.computed_at,
            **asdict(snapshot.scenario),
            **asdict(snapshot.values),
        )
        .on_conflict_do_nothing(index_elements=[PerformanceResult.identity_sha256])
        .returning(PerformanceResult.id)
    )
    if result_id is None:
        result_id = await session.scalar(
            select(PerformanceResult.id).where(PerformanceResult.identity_sha256 == identity)
        )
    if result_id is None:
        raise RuntimeError("Stored performance is not visible")
    return result_id
