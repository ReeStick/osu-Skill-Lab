import hashlib
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from osu_skill_lab.application.preparation import PreparedAnalysis, prepare_analysis
from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.analysis_repository import save_analysis
from osu_skill_lab.infrastructure.collection_file import (
    MAX_FILE_BYTES,
    CollectionEntry,
    read_collection_db,
    write_collection_db,
)
from osu_skill_lab.infrastructure.lab_models import LabLabelEvent
from osu_skill_lab.infrastructure.models import BeatmapInput
from osu_skill_lab.main import create_app

pytestmark = pytest.mark.integration
SOURCE = Path(__file__).resolve().parents[1] / "fixtures" / "analytic-v14.osu"


async def test_import_resolve_and_export_checksum_collection(
    migrated_engine: AsyncEngine, database_settings: Settings
) -> None:
    data = SOURCE.read_bytes()
    checksum = hashlib.md5(data, usedforsecurity=False).hexdigest()
    revision = data.replace(b"2800,1,0", b"2801,1,0")
    sessions = async_sessionmaker(migrated_engine, expire_on_commit=False)
    ids = []
    async with sessions() as session, session.begin():
        for raw in (data, revision):
            prepared = prepare_analysis(raw)
            assert isinstance(prepared, PreparedAnalysis)
            outcome = await save_analysis(session, prepared)
            ids.append(outcome.record.beatmap.input_id)
    app = create_app(database_settings)
    async with app.router.lifespan_context(app):
        app.state.database.session_factory.configure(bind=migrated_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            catalogue = (await client.get("/lab/api/collection")).json()
            assert catalogue["rows"][0]["md5"] == checksum
            entry = CollectionEntry("Тренировка ★", (checksum, "f" * 32))
            collection = (
                await client.post("/lab/api/collections/read", content=write_collection_db(entry))
            ).json()["collections"][0]
            assert collection == {"name": entry.name, "hashes": list(entry.hashes)}
            matches = (
                await client.post(
                    "/lab/api/collections/resolve",
                    json={"hashes": [checksum.upper(), checksum, "f" * 32]},
                )
            ).json()
            assert [m["status"] for m in matches] == ["matched", "missing"]
            assert matches[0]["row"]["md5"] == checksum and matches[0]["row"]["input_id"] == ids[0]
            assert matches[1]["row"] is None
            stable = await client.post("/lab/api/collections/export?target=stable", json=collection)
            assert stable.status_code == 200 and read_collection_db(stable.content).collections == (
                entry,
            )
            lazer = await client.post("/lab/api/collections/export?target=lazer", json=collection)
            assert lazer.status_code == 200
            with ZipFile(BytesIO(lazer.content)) as archive:
                assert archive.read("collection.db") == stable.content
                assert archive.read("osu!.import.cfg") == b""
            assert (
                await client.post("/lab/api/collections/read", content=b"bad")
            ).status_code == 422
            assert (
                await client.post("/lab/api/collections/read", content=b"0" * (MAX_FILE_BYTES + 1))
            ).status_code == 413
            assert (
                await client.post("/lab/api/collections/resolve", json={"hashes": ["123"]})
            ).status_code == 422
            # Simulate distinct byte revisions sharing the legacy hash.
            async with sessions() as session, session.begin():
                await session.execute(
                    update(BeatmapInput)
                    .where(BeatmapInput.id == ids[1])
                    .values(source_md5=bytes.fromhex(checksum))
                )
            ambiguous = (
                await client.post("/lab/api/collections/resolve", json={"hashes": [checksum]})
            ).json()
            assert ambiguous == [{"md5": checksum, "status": "ambiguous", "row": None}]
            async with sessions() as session:
                assert await session.scalar(select(func.count()).select_from(LabLabelEvent)) == 0
