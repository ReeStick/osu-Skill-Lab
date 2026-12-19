"""Threshold-free NoMod movement, slider and rhythm measurements."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import degrees, hypot, isclose, isfinite, pi
from statistics import median, quantiles
from typing import Literal

from osu_skill_lab.analysis.geometry import (
    EffectiveObject,
    signed_turn_radians,
    validate_effective_objects,
)
from osu_skill_lab.analysis.models import ParsedBeatmap, Slider, Spinner
from osu_skill_lab.analysis.playback import NOMOD, PlaybackContext

VERSION = "gameplay-transitions/2"
REFERENCE_SCHEMA = "official-gameplay/2"
ObjectKind = Literal["circle", "slider", "spinner"]


@dataclass(frozen=True, slots=True)
class SliderGeometry:
    span_count: int
    span_duration_ms: float
    path_distance_px: float


@dataclass(frozen=True, slots=True)
class GameplayObject(EffectiveObject):
    end_time_ms: float
    end_x: float
    end_y: float
    slider: SliderGeometry | None


@dataclass(frozen=True, slots=True)
class EngineMovement:
    """Values from the pinned difficulty preprocessor, with radius normalized to 50."""

    target_index: int
    delta_time_ms: float
    adjusted_delta_time_ms: float
    lazy_jump_distance_r50: float | None
    minimum_jump_distance_r50: float | None
    minimum_jump_time_ms: float | None
    angle_rad: float | None
    lazy_travel_distance_r50: float | None
    lazy_travel_time_ms: float | None
    travel_distance_r50: float | None
    travel_time_ms: float | None


@dataclass(frozen=True, slots=True)
class Transition:
    target_index: int
    from_kind: ObjectKind
    to_kind: ObjectKind
    start_ms: float
    end_ms: float
    onset_interval_ms: float
    interval_ratio_to_previous: float | None
    tail_gap_ms: float
    head_spacing_radii: float | None
    tail_spacing_radii: float | None
    tail_velocity_radii_per_second: float | None
    circle_spacing_ratio_to_previous: float | None
    signed_circle_turn_deg: float | None
    engine: EngineMovement


@dataclass(frozen=True, slots=True)
class SliderTraversal:
    object_index: int
    start_ms: float
    end_ms: float
    span_count: int
    span_duration_ms: float
    path_length_radii: float
    traversal_length_radii: float
    traversal_velocity_radii_per_second: float | None
    lazy_travel_distance_r50: float | None
    lazy_travel_time_ms: float | None
    engine_travel_distance_r50: float | None
    engine_travel_time_ms: float | None


@dataclass(frozen=True, slots=True)
class Distribution:
    count: int
    minimum: float | None
    p10: float | None
    median: float | None
    p90: float | None
    maximum: float | None


@dataclass(frozen=True, slots=True)
class GameplaySummary:
    total_objects: int
    total_circles: int
    total_sliders: int
    total_spinners: int
    total_transitions: int
    circle_circle_transitions: int
    circle_slider_transitions: int
    slider_circle_transitions: int
    slider_slider_transitions: int
    spinner_adjacent_transitions: int
    nonpositive_onset_intervals: int
    overlapping_target_intervals: int
    positive_onset_intervals_ms: Distribution
    onset_interval_ratios: Distribution
    head_spacing_radii: Distribution
    tail_spacing_radii: Distribution
    tail_gap_ms: Distribution
    tail_velocity_radii_per_second: Distribution
    circle_spacing_ratios: Distribution
    absolute_circle_turn_deg: Distribution
    slider_traversal_length_radii: Distribution
    slider_traversal_velocity_radii_per_second: Distribution
    engine_minimum_jump_distance_r50: Distribution
    engine_minimum_jump_time_ms: Distribution
    engine_lazy_slider_travel_distance_r50: Distribution
    engine_lazy_slider_travel_time_ms: Distribution


@dataclass(frozen=True, slots=True)
class GameplayReport:
    source_sha256: str
    parser_version: str
    algorithm_version: str
    reference_schema: str
    geometry_upstream_revision: str
    geometry_package_version: str
    mods: int
    clock_rate: float
    summary: GameplaySummary
    transitions: tuple[Transition, ...]
    sliders: tuple[SliderTraversal, ...]


def _validate_gameplay(
    beatmap: ParsedBeatmap,
    effective: tuple[GameplayObject, ...],
    preprocessing: tuple[EngineMovement, ...],
    rate: float,
) -> None:
    validate_effective_objects(beatmap, effective)
    if len(preprocessing) != max(0, len(effective) - 1):
        raise ValueError("Reference preprocessing count mismatch")
    for raw, obj in zip(beatmap.hit_objects, effective, strict=True):
        if (
            not all(isfinite(x) for x in (obj.end_x, obj.end_y, obj.end_time_ms))
            or obj.end_time_ms < obj.time_ms
        ):
            raise ValueError("Invalid effective object end")
        if isinstance(raw, Slider):
            slider = obj.slider
            if (
                slider is None
                or slider.span_count != raw.spans
                or not all(
                    isfinite(x) and x >= 0
                    for x in (slider.span_duration_ms, slider.path_distance_px)
                )
                or not isclose(
                    slider.span_duration_ms * slider.span_count,
                    obj.end_time_ms - obj.time_ms,
                    rel_tol=1e-8,
                    abs_tol=1e-6,
                )
            ):
                raise ValueError("Effective slider traversal mismatch")
        elif obj.slider is not None or obj.end_time_ms != (
            raw.end_time_ms if isinstance(raw, Spinner) else raw.start_time_ms
        ):
            raise ValueError("Effective object duration mismatch")
    for i, ((left, right), engine) in enumerate(
        zip(pairwise(effective), preprocessing, strict=True), start=1
    ):
        if (
            engine.target_index != i
            or not isclose(
                engine.delta_time_ms,
                (right.time_ms - left.time_ms) / rate,
                rel_tol=1e-10,
                abs_tol=1e-9,
            )
            or engine.adjusted_delta_time_ms != max(25, engine.delta_time_ms)
        ):
            raise ValueError("Reference transition identity mismatch")
        movement = left.kind != "spinner" and right.kind != "spinner"
        _validate_optional_values(
            (
                engine.lazy_jump_distance_r50,
                engine.minimum_jump_distance_r50,
                engine.minimum_jump_time_ms,
            ),
            movement,
        )
        _validate_optional_values(
            (
                engine.lazy_travel_distance_r50,
                engine.lazy_travel_time_ms,
                engine.travel_distance_r50,
                engine.travel_time_ms,
            ),
            right.kind == "slider",
        )
        if engine.angle_rad is not None and not (
            movement and isfinite(engine.angle_rad) and 0 <= engine.angle_rad <= pi
        ):
            raise ValueError("Reference angle mismatch")


def _validate_optional_values(values: tuple[float | None, ...], present: bool) -> None:
    for value in values:
        if present:
            if value is None or not isfinite(value) or value < 0:
                raise ValueError("Invalid reference movement")
        elif value is not None:
            raise ValueError("Unexpected reference movement")


def _ratio(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous <= 0:
        return None
    return current / previous


def _circle_turn(a: GameplayObject, b: GameplayObject, c: GameplayObject) -> float | None:
    if not (a.kind == b.kind == c.kind == "circle" and a.time_ms < b.time_ms < c.time_ms):
        return None
    turn = signed_turn_radians((b.x - a.x, b.y - a.y), (c.x - b.x, c.y - b.y))
    return degrees(turn) if turn is not None else None


def distribution(values: Sequence[float | None]) -> Distribution:
    available = [value for value in values if value is not None]
    if not all(isfinite(value) for value in available):
        raise ValueError("Non-finite gameplay measurement")
    if not available:
        return Distribution(0, None, None, None, None, None)
    deciles = (
        quantiles(available, n=10, method="inclusive") if len(available) > 1 else available * 9
    )
    return Distribution(
        len(available), min(available), deciles[0], median(available), deciles[-1], max(available)
    )


def _measure_transitions(
    effective: tuple[GameplayObject, ...], preprocessing: tuple[EngineMovement, ...], rate: float
) -> tuple[Transition, ...]:
    transitions: list[Transition] = []
    previous_interval: float | None = None
    previous_circle_spacing: float | None = None
    for i, (left, right) in enumerate(pairwise(effective), start=1):
        interval = (right.time_ms - left.time_ms) / rate
        gap = (right.time_ms - left.end_time_ms) / rate
        has_targets = left.kind != "spinner" and right.kind != "spinner"
        rhythm = interval if has_targets and interval > 0 else None
        head_spacing = (
            hypot(right.x - left.x, right.y - left.y) / right.radius if has_targets else None
        )
        tail_spacing = (
            hypot(right.x - left.end_x, right.y - left.end_y) / right.radius
            if has_targets
            else None
        )
        circle_spacing = (
            head_spacing if left.kind == right.kind == "circle" and interval > 0 else None
        )
        transitions.append(
            Transition(
                target_index=i,
                from_kind=left.kind,
                to_kind=right.kind,
                start_ms=left.time_ms,
                end_ms=right.time_ms,
                onset_interval_ms=interval,
                interval_ratio_to_previous=_ratio(rhythm, previous_interval),
                tail_gap_ms=gap,
                head_spacing_radii=head_spacing,
                tail_spacing_radii=tail_spacing,
                tail_velocity_radii_per_second=(
                    1000 * tail_spacing / gap if tail_spacing is not None and gap > 0 else None
                ),
                circle_spacing_ratio_to_previous=_ratio(circle_spacing, previous_circle_spacing),
                signed_circle_turn_deg=(
                    _circle_turn(effective[i - 2], left, right) if i >= 2 else None
                ),
                engine=preprocessing[i - 1],
            )
        )
        previous_interval = rhythm
        previous_circle_spacing = circle_spacing
    return tuple(transitions)


def _measure_sliders(
    effective: tuple[GameplayObject, ...], preprocessing: tuple[EngineMovement, ...], rate: float
) -> tuple[SliderTraversal, ...]:
    sliders: list[SliderTraversal] = []
    for i, obj in enumerate(effective):
        if obj.slider is None:
            continue
        path_length = obj.slider.path_distance_px / obj.radius
        traversal_length = path_length * obj.slider.span_count
        duration = (obj.end_time_ms - obj.time_ms) / rate
        engine = preprocessing[i - 1] if i > 0 else None
        sliders.append(
            SliderTraversal(
                object_index=i,
                start_ms=obj.time_ms,
                end_ms=obj.end_time_ms,
                span_count=obj.slider.span_count,
                span_duration_ms=obj.slider.span_duration_ms / rate,
                path_length_radii=path_length,
                traversal_length_radii=traversal_length,
                traversal_velocity_radii_per_second=(
                    1000 * traversal_length / duration if duration > 0 else None
                ),
                lazy_travel_distance_r50=engine.lazy_travel_distance_r50 if engine else None,
                lazy_travel_time_ms=engine.lazy_travel_time_ms if engine else None,
                engine_travel_distance_r50=engine.travel_distance_r50 if engine else None,
                engine_travel_time_ms=engine.travel_time_ms if engine else None,
            )
        )
    return tuple(sliders)


def summarize_gameplay(
    effective: Sequence[GameplayObject],
    transitions: Sequence[Transition],
    sliders: Sequence[SliderTraversal],
) -> GameplaySummary:
    return GameplaySummary(
        total_objects=len(effective),
        total_circles=sum(obj.kind == "circle" for obj in effective),
        total_sliders=sum(obj.kind == "slider" for obj in effective),
        total_spinners=sum(obj.kind == "spinner" for obj in effective),
        total_transitions=len(transitions),
        circle_circle_transitions=sum(t.from_kind == t.to_kind == "circle" for t in transitions),
        circle_slider_transitions=sum(
            t.from_kind == "circle" and t.to_kind == "slider" for t in transitions
        ),
        slider_circle_transitions=sum(
            t.from_kind == "slider" and t.to_kind == "circle" for t in transitions
        ),
        slider_slider_transitions=sum(t.from_kind == t.to_kind == "slider" for t in transitions),
        spinner_adjacent_transitions=sum(
            t.from_kind == "spinner" or t.to_kind == "spinner" for t in transitions
        ),
        nonpositive_onset_intervals=sum(t.onset_interval_ms <= 0 for t in transitions),
        overlapping_target_intervals=sum(
            t.tail_gap_ms < 0 and t.head_spacing_radii is not None for t in transitions
        ),
        positive_onset_intervals_ms=distribution(
            [
                t.onset_interval_ms
                for t in transitions
                if t.onset_interval_ms > 0 and t.head_spacing_radii is not None
            ]
        ),
        onset_interval_ratios=distribution([t.interval_ratio_to_previous for t in transitions]),
        head_spacing_radii=distribution([t.head_spacing_radii for t in transitions]),
        tail_spacing_radii=distribution([t.tail_spacing_radii for t in transitions]),
        tail_gap_ms=distribution(
            [t.tail_gap_ms for t in transitions if t.tail_spacing_radii is not None]
        ),
        tail_velocity_radii_per_second=distribution(
            [t.tail_velocity_radii_per_second for t in transitions]
        ),
        circle_spacing_ratios=distribution(
            [t.circle_spacing_ratio_to_previous for t in transitions]
        ),
        absolute_circle_turn_deg=distribution(
            [
                abs(t.signed_circle_turn_deg) if t.signed_circle_turn_deg is not None else None
                for t in transitions
            ]
        ),
        slider_traversal_length_radii=distribution([s.traversal_length_radii for s in sliders]),
        slider_traversal_velocity_radii_per_second=distribution(
            [s.traversal_velocity_radii_per_second for s in sliders]
        ),
        engine_minimum_jump_distance_r50=distribution(
            [t.engine.minimum_jump_distance_r50 for t in transitions]
        ),
        engine_minimum_jump_time_ms=distribution(
            [t.engine.minimum_jump_time_ms for t in transitions]
        ),
        engine_lazy_slider_travel_distance_r50=distribution(
            [s.lazy_travel_distance_r50 for s in sliders]
        ),
        engine_lazy_slider_travel_time_ms=distribution([s.lazy_travel_time_ms for s in sliders]),
    )


def measure_gameplay(
    beatmap: ParsedBeatmap,
    effective: tuple[GameplayObject, ...],
    preprocessing: tuple[EngineMovement, ...],
    *,
    upstream_revision: str,
    package_version: str,
    playback: PlaybackContext = NOMOD,
) -> GameplayReport:
    _validate_gameplay(beatmap, effective, preprocessing, playback.clock_rate)
    transitions = _measure_transitions(effective, preprocessing, playback.clock_rate)
    sliders = _measure_sliders(effective, preprocessing, playback.clock_rate)
    summary = summarize_gameplay(effective, transitions, sliders)
    return GameplayReport(
        beatmap.source_sha256,
        beatmap.parser_version,
        VERSION,
        REFERENCE_SCHEMA,
        upstream_revision,
        package_version,
        playback.mods,
        playback.clock_rate,
        summary,
        transitions,
        sliders,
    )
