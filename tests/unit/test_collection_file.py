import json
import os
import struct
import subprocess
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from osu_skill_lab.infrastructure.collection_file import (
    FORMAT_VERSION,
    CollectionEntry,
    lazer_import_package,
    read_collection_db,
    write_collection_db,
)


def test_legacy_strings_use_utf8_byte_length_and_seven_bit_encoding() -> None:
    name = "Ж" * 70
    entry = CollectionEntry(name, ("A" * 32, "b" * 32, "a" * 32))
    data = write_collection_db(entry)
    assert data[:8] == struct.pack("<ii", FORMAT_VERSION, 1)
    assert data[8:11] == b"\x0b\x8c\x01"  # 140 UTF-8 bytes
    assert read_collection_db(data).collections == (CollectionEntry(name, ("a" * 32, "b" * 32)),)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        struct.pack("<ii", 20150203, -1),
        struct.pack("<ii", 20150203, 1) + b"\xff",
        struct.pack("<ii", 20150203, 1) + b"\x0b\xff\xff\xff\xff\xff",
        struct.pack("<ii", 20150203, 0) + b"trailing",
        struct.pack("<ii", 20150203, 1) + b"\x0b\x01\xff",
    ],
)
def test_reject_invalid_legacy_database(data: bytes) -> None:
    with pytest.raises(ValueError):
        read_collection_db(data)


def test_actual_lazer_package_import_and_checksum_merge(tmp_path: Path) -> None:
    reference = os.getenv("OSU_CURRENT_REFERENCE_DLL")
    if not reference:
        pytest.skip("Set OSU_CURRENT_REFERENCE_DLL for the pinned lazer collection importer")
    first, second, realm = (tmp_path / name for name in ("first", "second", "realm"))
    for folder, hashes in ((first, ("a" * 32, "b" * 32)), (second, ("b" * 32, "c" * 32))):
        folder.mkdir()
        package = lazer_import_package(CollectionEntry("Подборка ★", hashes))
        with ZipFile(BytesIO(package)) as archive:
            assert set(archive.namelist()) == {"collection.db", "osu!.import.cfg"}
            for name in ("collection.db", "osu!.import.cfg"):
                (folder / name).write_bytes(archive.read(name))
    realm.mkdir()
    output = subprocess.check_output(
        [
            os.getenv("OSU_CURRENT_DOTNET", "dotnet"),
            reference,
            "--collection-probe",
            str(realm),
            str(first),
            str(first),
            str(second),
        ],
        timeout=60,
    )
    result = json.loads(output)
    assert result["counts"] == [1, 1, 1]
    assert result["collections"] == [
        {"name": "Подборка ★", "hashes": ["a" * 32, "b" * 32, "c" * 32]}
    ]
