from typing import Annotated, Literal

from pydantic import Field, field_validator

from osu_skill_lab.application.lab_contracts import Contract, LabRow
from osu_skill_lab.infrastructure.collection_file import MAX_HASHES, MAX_NAME_BYTES

Checksum = Annotated[str, Field(pattern=r"^[0-9a-fA-F]{32}$")]


class CollectionHashes(Contract):
    hashes: list[Checksum] = Field(min_length=1, max_length=MAX_HASHES)

    @field_validator("hashes")
    @classmethod
    def normalize(cls, hashes: list[str]) -> list[str]:
        return list(dict.fromkeys(value.lower() for value in hashes))


class CollectionExport(CollectionHashes):
    name: str = Field(min_length=1, max_length=MAX_NAME_BYTES)

    @field_validator("name")
    @classmethod
    def valid_name(cls, name: str) -> str:
        if not name.strip() or "\x00" in name or len(name.encode("utf-8")) > MAX_NAME_BYTES:
            raise ValueError("Invalid collection name")
        return name


class CollectionMatch(Contract):
    md5: str
    status: Literal["matched", "missing", "ambiguous"]
    row: LabRow | None = None
