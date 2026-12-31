"""Pinned official seed. The compressed snapshot and members stay in RAM."""

import bz2
import hashlib
import io
import re
import tarfile
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import BinaryIO

import httpx

from osu_skill_lab.analysis.models import ParserLimits
from osu_skill_lab.application.sources import MirrorError
from osu_skill_lab.infrastructure.hinamizawa import _retry_after

NAME = "2026_12_01_osu_files"
DATE = datetime(2026, 12, 1, tzinfo=UTC)
URL = f"https://data.ppy.sh/{NAME}.tar.bz2"
SIZE = 1486805901
DIGEST = bytes.fromhex("d22893fe28ca9e238bb021b1c26906daa2f75e7286824dd0913e77aeab4b8cd3")


def download() -> io.BytesIO:
    buf = io.BytesIO()
    with httpx.stream("GET", URL, timeout=90, headers={"User-Agent": "osu-skill-lab/0.1.0"}) as r:
        if r.status_code in (401, 403):
            raise MirrorError("archive_forbidden", "Access denied by data.ppy.sh")
        if r.status_code != 200:
            raise MirrorError(
                "archive_unavailable",
                "Snapshot not available",
                retryable=True,
                retry_after=_retry_after(r.headers.get("Retry-After")),
            )
        for chunk in r.iter_bytes(1024 * 1024):
            if buf.tell() + len(chunk) > SIZE:
                raise ValueError("Unexpected archive length")
            buf.write(chunk)
    buf.seek(0)
    return buf


def verify(stream: BinaryIO) -> None:
    h = hashlib.sha256()
    while data := stream.read(1024 * 1024):
        h.update(data)
    if stream.tell() != SIZE or h.digest() != DIGEST:
        raise ValueError("Archive checksum mismatch")
    stream.seek(0)


def members(stream: BinaryIO, offset: int = 0) -> Iterator[tuple[int, bytes]]:
    """Resume by validated member ordinal, never extract paths to disk."""
    maximum = ParserLimits().max_file_bytes
    pattern = re.compile(rf"{NAME}/([1-9][0-9]{{0,11}})\.osu")
    count = 0
    with (
        bz2.BZ2File(stream) as compressed,
        tarfile.open(fileobj=compressed, mode="r|", bufsize=1024 * 1024) as archive,
    ):
        for item in archive:
            archive.members.clear()  # type: ignore[attr-defined]  # bound tarfile index on 3.12
            match = pattern.fullmatch(item.name)
            if not match or not item.isreg():
                continue
            count += 1
            if count <= offset:
                continue
            if not 0 < item.size <= maximum:
                yield int(match[1]), b""
                continue
            source = archive.extractfile(item)
            if source is None:
                raise ValueError("Missing tar member")
            with source:
                yield int(match[1]), source.read(maximum + 1)
    if not count or count < offset:
        raise ValueError("Missing archive entries")
