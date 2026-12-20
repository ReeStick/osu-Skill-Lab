from typing import Annotated

from pydantic import Field, model_validator

from osu_skill_lab.analysis.catalogue_segments import WindowValues
from osu_skill_lab.analysis.pattern_candidates import Kind, PatternSpan
from osu_skill_lab.application.lab_contracts import Contract, LabRow


class SegmentSearch(Contract):
    q: str = Field(default="", max_length=200)
    after_id: int = Field(default=0, ge=0, le=2**63 - 1)
    limit: int = Field(default=50, ge=1, le=100)
    candidate: Kind | None = None
    min_notes: int | None = Field(default=None, ge=1, le=2**31 - 1)
    min_rate: float | None = Field(default=None, ge=0)
    min_duration_ms: float | None = Field(default=None, ge=0)
    max_interval_ms: float | None = Field(default=None, gt=0)
    min_head_spacing_radii: float | None = Field(default=None, ge=0)
    min_tail_spacing_radii: float | None = Field(default=None, ge=0)
    min_visible_heads: float | None = Field(default=None, ge=0)
    min_movement_mass: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def window_only(self) -> "SegmentSearch":
        if self.candidate is not None and (
            self.min_visible_heads is not None or self.min_movement_mass is not None
        ):
            raise ValueError("Visibility and load filters require measured windows")
        return self


class SegmentSearchHit(Contract):
    row: LabRow
    identity_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    evidence: WindowValues | PatternSpan


class SegmentSearchPage(Contract):
    rows: list[SegmentSearchHit]
    next_cursor: int | None
    covered_maps: int
    catalogue_maps: int
    configuration_sha256: str


class SkillSearch(Contract):
    skill: Kind
    q: str = Field(default="", max_length=200)
    cursor: str | None = Field(default=None, pattern=r"^[0-9]{1,7}\.[0-9]{1,19}$")
    limit: int = Field(default=50, ge=1, le=100)


class SkillHit(Contract):
    row: LabRow
    identity_sha256: str
    evidence: PatternSpan
    score: int
    coverage: float
    duration_ms: float
    sections: int
    longest_transitions: int
    peak_movement_mass: float


class SkillPage(Contract):
    rows: list[SkillHit]
    next_cursor: str | None
    covered_maps: int
    catalogue_maps: int
    ranking_version: str
