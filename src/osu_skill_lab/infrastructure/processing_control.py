"""Shared database gate for background map processing and archive discovery."""

import asyncio
import re
from datetime import date
from html.parser import HTMLParser

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.infrastructure.account_models import ProcessingControl
from osu_skill_lab.infrastructure.database import Database


async def processing_paused(session: AsyncSession, *, lock: bool = False) -> bool:
    query = select(ProcessingControl.paused).where(ProcessingControl.id == 1)
    if lock:
        query = query.with_for_update(read=True)
    return bool(await session.scalar(query))


async def wait_until_running(database: Database) -> None:
    while True:
        async with database.session() as session:
            if not await processing_paused(session):
                return
        await asyncio.sleep(2)


class ArchiveIndex(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.archives: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        name = dict(attrs).get("href") or ""
        if re.fullmatch(r"\d{4}_\d{2}_\d{2}_osu_files\.tar\.bz2", name):
            try:
                date.fromisoformat(name[:10].replace("_", "-"))
            except ValueError:
                return
            self.archives.add(name.removesuffix(".tar.bz2"))


async def find_archive() -> str:
    async with (
        httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client,
        client.stream(
            "GET", "https://data.ppy.sh/", headers={"User-Agent": "Mattern/0.1"}
        ) as response,
    ):
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > 1024 * 1024:
                raise ValueError("Archive index too large")
    index = ArchiveIndex()
    index.feed(data.decode("utf-8"))
    if not index.archives:
        raise ValueError("No map archives")
    return max(index.archives)
