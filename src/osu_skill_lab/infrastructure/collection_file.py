"""Bounded legacy osu! collection.db codec and lazer import package."""

import re
import struct
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_COLLECTIONS = 256
MAX_HASHES = 5000
MAX_TOTAL_HASHES = 20_000
MAX_NAME_BYTES = 1024
FORMAT_VERSION = 20150203
MD5 = re.compile(r"[0-9a-fA-F]{32}")


@dataclass(frozen=True, slots=True)
class CollectionEntry:
    name: str
    hashes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CollectionFile:
    version: int
    collections: tuple[CollectionEntry, ...]


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.stream = BytesIO(data)

    def read(self, size: int) -> bytes:
        value = self.stream.read(size)
        if len(value) != size:
            raise ValueError("Truncated collection.db")
        return value

    def integer(self) -> int:
        return int(struct.unpack("<i", self.read(4))[0])

    def string(self, limit: int) -> str:
        marker = self.read(1)[0]
        if marker == 0:
            return ""
        if marker != 0x0B:
            raise ValueError("Invalid collection.db string marker")
        length = 0
        for shift in range(0, 35, 7):
            part = self.read(1)[0]
            length |= (part & 0x7F) << shift
            if length > limit:
                raise ValueError("Collection string exceeds limit")
            if part < 0x80:
                try:
                    return self.read(length).decode("utf-8")
                except UnicodeDecodeError:
                    raise ValueError("Invalid collection.db UTF-8") from None
        raise ValueError("Invalid collection.db string length")


def read_collection_db(data: bytes) -> CollectionFile:
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Collection file exceeds size limit")
    reader = _Reader(data)
    version = reader.integer()
    count = reader.integer()
    if not 0 <= count <= MAX_COLLECTIONS:
        raise ValueError("Collection count exceeds limit")
    collections = []
    total = 0
    for _ in range(count):
        name = reader.string(MAX_NAME_BYTES)
        if "\x00" in name:
            raise ValueError("Collection name contains NUL")
        size = reader.integer()
        total += size
        if not 0 <= size <= MAX_HASHES or total > MAX_TOTAL_HASHES:
            raise ValueError("Collection hash count exceeds limit")
        hashes = []
        for _ in range(size):
            value = reader.string(32)
            if not MD5.fullmatch(value):
                raise ValueError("Invalid beatmap MD5 in collection.db")
            hashes.append(value.lower())
        collections.append(CollectionEntry(name, tuple(dict.fromkeys(hashes))))
    if reader.stream.read(1):
        raise ValueError("Unexpected trailing bytes in collection.db")
    return CollectionFile(version, tuple(collections))


def _write_string(stream: BytesIO, value: str) -> None:
    data = value.encode("utf-8")
    stream.write(b"\x0b")
    length = len(data)
    while length >= 128:
        stream.write(bytes([(length & 0x7F) | 0x80]))
        length >>= 7
    stream.write(bytes([length]))
    stream.write(data)


def write_collection_db(entry: CollectionEntry) -> bytes:
    if (
        not entry.name.strip()
        or "\x00" in entry.name
        or len(entry.name.encode("utf-8")) > MAX_NAME_BYTES
    ):
        raise ValueError("Invalid collection name")
    if not 1 <= len(entry.hashes) <= MAX_HASHES or any(
        not MD5.fullmatch(value) for value in entry.hashes
    ):
        raise ValueError("Invalid collection hashes")
    hashes = tuple(dict.fromkeys(value.lower() for value in entry.hashes))
    stream = BytesIO()
    stream.write(struct.pack("<ii", FORMAT_VERSION, 1))
    _write_string(stream, entry.name)
    stream.write(struct.pack("<i", len(hashes)))
    for value in hashes:
        _write_string(stream, value)
    return stream.getvalue()


def lazer_import_package(entry: CollectionEntry) -> bytes:
    # The pinned desktop LegacyImportManager recognises a folder containing osu!.*.cfg.
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("collection.db", write_collection_db(entry))
        archive.writestr("osu!.import.cfg", b"")
    return stream.getvalue()
