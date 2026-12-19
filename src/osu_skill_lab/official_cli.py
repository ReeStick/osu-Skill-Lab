"""Explicit local official calculator entry point."""

import asyncio
import json
import sys
from dataclasses import asdict, fields
from pathlib import Path

from osu_skill_lab.analysis.models import ParserLimits
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.analysis.performance import ScoreScenario
from osu_skill_lab.analysis.playback import PlaybackContext
from osu_skill_lab.infrastructure.official_engine import OfficialReport, calculate_official


async def _store(data: bytes, report: OfficialReport) -> dict[str, object]:
    from sqlalchemy.exc import SQLAlchemyError

    from osu_skill_lab.application.official_storage import persist_official
    from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
    from osu_skill_lab.config import Settings
    from osu_skill_lab.infrastructure.database import Database

    prepared = prepare_analysis(data)
    if not isinstance(prepared, PreparedAnalysis):
        raise ValueError(prepared.message)
    database = Database(Settings())
    try:
        async with database.session() as session, session.begin():
            return asdict(
                await persist_official(session, prepared, report.difficulty, report.performance)
            )
    except SQLAlchemyError:
        raise ValueError("Official snapshot persistence unavailable") from None
    finally:
        await database.close()


def inspect_official_command(
    source: Path,
    reference_dll: Path,
    dotnet: str,
    playback: PlaybackContext,
    strains: bool,
    perfect_score: bool,
    score_json: Path | None,
    store: bool,
) -> int:
    try:
        if source.suffix.casefold() != ".osu" or not source.is_file():
            raise ValueError("Expected one .osu file")
        with source.open("rb") as stream:
            data = stream.read(ParserLimits().max_file_bytes + 1)
        beatmap = parse_osu(data)
        score = None
        if score_json is not None:
            with score_json.open("rb") as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError("Score scenario is too large")
            values = json.loads(raw)
            if not isinstance(values, dict) or set(values) != {
                f.name for f in fields(ScoreScenario)
            }:
                raise ValueError("Expected complete score scenario fields")
            score = ScoreScenario(**values)
        report = calculate_official(
            data,
            beatmap,
            reference_dll,
            dotnet=dotnet,
            playback=playback,
            include_strains=strains,
            score=score,
            perfect_score=perfect_score,
        )
        output = asdict(report)
        if store:
            output["stored"] = asyncio.run(_store(data, report))
        print(json.dumps(output, default=str, allow_nan=False))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
