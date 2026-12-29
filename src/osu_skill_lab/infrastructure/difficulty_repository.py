from dataclasses import asdict, fields
from typing import Literal, cast

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.difficulty import (
    DifficultyConfiguration,
    DifficultySnapshot,
    DifficultyValues,
)
from osu_skill_lab.infrastructure.difficulty_models import DifficultyResult

_CONFIGURATION = TypeAdapter(DifficultyConfiguration)


async def save_snapshot(session: AsyncSession, input_id: int, snapshot: DifficultySnapshot) -> bool:
    numbers = (
        asdict(snapshot.values)
        if snapshot.values is not None
        else {field.name: None for field in fields(DifficultyValues)}
    )
    statement = insert(DifficultyResult).values(
        input_id=input_id,
        identity_sha256=bytes.fromhex(snapshot.identity_sha256),
        parser_version=snapshot.parser_version,
        configuration=asdict(snapshot.configuration),
        status=snapshot.status,
        error_code=snapshot.error_code,
        elapsed_ms=snapshot.elapsed_ms,
        computed_at=snapshot.computed_at,
        **numbers,
    )
    # A failed attempt can be recovered; completed and unsupported results are immutable.
    if snapshot.status != "failed":
        statement = statement.on_conflict_do_update(
            index_elements=[DifficultyResult.identity_sha256],
            set_={
                "status": statement.excluded.status,
                "error_code": statement.excluded.error_code,
                "elapsed_ms": statement.excluded.elapsed_ms,
                "computed_at": statement.excluded.computed_at,
                **{name: getattr(statement.excluded, name) for name in numbers},
            },
            where=DifficultyResult.status == "failed",
        )
    else:
        statement = statement.on_conflict_do_nothing(
            index_elements=[DifficultyResult.identity_sha256]
        )
    return await session.scalar(statement.returning(DifficultyResult.id)) is not None


async def list_snapshots(
    session: AsyncSession, input_ids: list[int]
) -> dict[int, tuple[DifficultySnapshot, ...]]:
    if not input_ids:
        return {}
    rows = await session.scalars(
        select(DifficultyResult)
        .where(DifficultyResult.input_id.in_(input_ids))
        .order_by(DifficultyResult.id)
    )
    grouped: dict[int, list[DifficultySnapshot]] = {}
    for row in rows:
        values = (
            DifficultyValues(
                **{field.name: getattr(row, field.name) for field in fields(DifficultyValues)}
            )
            if row.status == "complete"
            else None
        )
        snapshot = DifficultySnapshot(
            row.identity_sha256.hex(),
            row.parser_version,
            _CONFIGURATION.validate_python(row.configuration),
            cast(Literal["complete", "unsupported", "failed"], row.status),
            row.error_code,
            values,
            row.elapsed_ms,
            row.computed_at,
        )
        grouped.setdefault(row.input_id, []).append(snapshot)
    return {key: tuple(value) for key, value in grouped.items()}
