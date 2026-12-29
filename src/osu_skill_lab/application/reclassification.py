"""Reclassify saved catalogue measurements in bounded, restartable transactions."""

from osu_skill_lab.config import Settings
from osu_skill_lab.infrastructure.database import Database
from osu_skill_lab.infrastructure.segment_repository import reclassify_batch


async def reclassify_catalogue() -> int:
    db = Database(Settings())
    after_id = 0
    total = 0
    try:
        while True:
            async with db.session() as session, session.begin():
                last_id, created = await reclassify_batch(session, after_id)
            total += created
            if last_id == after_id:
                return total
            after_id = last_id
    finally:
        await db.close()
