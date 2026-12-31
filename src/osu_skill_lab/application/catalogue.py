"""Read contracts for the map catalogue."""

import re
import shlex
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from osu_skill_lab.analysis.catalogue_segments import SegmentMetadata
from osu_skill_lab.analysis.classifier import TAGS
from osu_skill_lab.analysis.map_skills import SkillCoverage
from osu_skill_lab.analysis.pattern_candidates import Kind
from osu_skill_lab.analysis.skill_profile import Role
from osu_skill_lab.application.contracts import AnalysisRecord

TagScope = Literal["model", "primary", "any", "trial"]

TAG_MIN_SR = 4.0
LOW_SR_EXCEPTIONS = frozenset({"slider tech", "reading"})


def visible_predictions(tags: list[str] | None, sr: float | None) -> list[str] | None:
    if tags is None or sr is None or sr >= TAG_MIN_SR:
        return tags
    return [t for t in tags if t in LOW_SR_EXCEPTIONS]


NUMBER = re.compile(
    r"(stars?|sr|ar|od|cs|hp|bpm|length)(>=|<=|!=|==|=|>|<)([0-9]{1,7}(?:[.][0-9]+)?)",
    re.I,
)


def search_terms(query: str) -> tuple[list[str], list[tuple[str, str, float]], list[str]]:
    words, bounds, tags = [], [], []
    lexer = shlex.shlex(query, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = lexer.escape = ""
    lexer.quotes = '"'
    try:
        tokens = list(lexer)
    except ValueError as exc:
        raise ValueError("Закройте кавычки в строке поиска") from exc
    for token in tokens:
        match = NUMBER.fullmatch(token)
        if match:
            name, op, value = match.groups()
            bounds.append((name.lower(), op, float(value)))
        elif token.lower().lstrip("-").startswith("tag="):
            tags.append(("-" if token.startswith("-") else "") + token.split("=", 1)[1].lower())
        elif re.match(r"^(stars?|sr|ar|od|cs|hp|bpm|length)[<>=!]", token, re.I):
            raise ValueError("Проверьте числовой фильтр")
        elif token:
            words.append(token)
    return words, bounds, tags


class CatalogueFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    scope: TagScope = "model"
    newest: bool = False
    group: Literal["map", "set"] = "map"
    sort: Literal["match", "stars_desc", "stars_asc", "recent"] = "match"
    q: str = Field(default="", max_length=200)
    tag: list[str] = Field(default_factory=list, max_length=58)
    skill: Kind | None = None
    min_sr: float | None = Field(default=None, ge=0)
    max_sr: float | None = Field(default=None, ge=0)
    min_ar: float | None = Field(default=None, ge=0, le=10)
    max_ar: float | None = Field(default=None, ge=0, le=10)
    min_od: float | None = Field(default=None, ge=0, le=10)
    max_od: float | None = Field(default=None, ge=0, le=10)
    limit: int = Field(default=30, ge=1, le=100)
    cursor: str | None = Field(
        default=None, pattern=r"^-?[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?:[0-9]{1,19}$"
    )

    @model_validator(mode="after")
    def bounds(self) -> "CatalogueFilters":
        if self.skill and self.scope != "model":
            raise ValueError("Use tag for weighted search")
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


class WeightedTag(BaseModel):
    tag: str
    role: Role
    difficulty_share: float
    note_coverage: float | None
    episodes: int | None


class CatalogueRow(BaseModel):
    weighted_tags: list[WeightedTag] | None = None
    analysis_id: int
    title: str
    artist: str
    creator: str
    difficulty_name: str
    beatmap_id: int | None
    beatmap_set_id: int | None = None
    sr: float | None
    ar: float
    od: float
    current: bool
    tags: list[ClassifiedSkill]
    predictions: list[str] | None = None


class SyncStatus(BaseModel):
    revision: int
    imported: int
    skipped: int
    archive: str | None
    completed_at: datetime | None
    checked_at: datetime | None
    issue: str | None


class StyleOverview(BaseModel):
    # Index i represents [i, i+1), the final bucket includes all ratings >= 10.
    counts: dict[str, list[int]]
    rated_maps: int


class CataloguePage(BaseModel):
    catalogue_sets: int | None = None
    set_leaders: dict[int, list[str]] = Field(default_factory=dict)
    rows: list[CatalogueRow]
    next_cursor: str | None
    classified_maps: int = 0
    available_tags: tuple[str, ...] = TAGS
    covered_maps: int
    catalogue_maps: int


class SkillVersion(BaseModel):
    snapshot: SegmentMetadata
    skills: list[ClassifiedSkill]
    legacy_coverage: dict[str, float]


class MapDetail(BaseModel):
    sr: float | None = None
    weighted_tags: list[WeightedTag] | None = None
    predictions: list[str] | None = None
    analysis: AnalysisRecord
    current_identity: str | None
    versions: list[SkillVersion]
