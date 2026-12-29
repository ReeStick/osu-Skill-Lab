"""Read contracts for the map catalogue."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata
from osu_skill_lab.analysis.map_skills import SkillCoverage
from osu_skill_lab.analysis.pattern_candidates import Kind
from osu_skill_lab.application.contracts import AnalysisRecord


class CatalogueFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    q: str = Field(default="", max_length=200)
    skill: Kind | None = None
    min_sr: float | None = Field(default=None, ge=0)
    max_sr: float | None = Field(default=None, ge=0)
    min_ar: float | None = Field(default=None, ge=0, le=10)
    max_ar: float | None = Field(default=None, ge=0, le=10)
    min_od: float | None = Field(default=None, ge=0, le=10)
    max_od: float | None = Field(default=None, ge=0, le=10)
    limit: int = Field(default=30, ge=1, le=100)
    cursor: str | None = Field(
        default=None, pattern=r"^[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?:[0-9]{1,19}$"
    )

    @model_validator(mode="after")
    def bounds(self) -> "CatalogueFilters":
        for low, high in (
            (self.min_sr, self.max_sr),
            (self.min_ar, self.max_ar),
            (self.min_od, self.max_od),
        ):
            if low is not None and high is not None and low > high:
                raise ValueError("Minimum exceeds maximum")
        return self


@dataclass(frozen=True, slots=True)
class ClassifiedSkill(SkillCoverage):
    group: Literal["pattern", "ability"]
    parent: str | None
    is_main: bool
    difficulty_share: float | None = None
    aim_share: float | None = None
    speed_share: float | None = None


class CatalogueRow(BaseModel):
    analysis_id: int
    title: str
    artist: str
    creator: str
    difficulty_name: str
    beatmap_id: int | None
    sr: float | None
    ar: float
    od: float
    current: bool
    tags: list[ClassifiedSkill]


class CataloguePage(BaseModel):
    rows: list[CatalogueRow]
    next_cursor: str | None
    covered_maps: int
    catalogue_maps: int


class SkillVersion(BaseModel):
    snapshot: SegmentMetadata
    skills: list[ClassifiedSkill]
    legacy_coverage: dict[str, float]


class MapDetail(BaseModel):
    analysis: AnalysisRecord
    current_identity: str | None
    versions: list[SkillVersion]
