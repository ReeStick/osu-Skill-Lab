import os
from pathlib import Path

import pytest

from osu_skill_lab.analysis.geometry import (
    EffectiveObject,
    GeometryQuery,
    GeometryReport,
    GeometryRun,
    measure_effective_runs,
)
from osu_skill_lab.analysis.models import HitCircle
from osu_skill_lab.analysis.parser import parse_osu
from osu_skill_lab.infrastructure.reference_geometry import inspect_geometry

from .test_difficulty import HEADER, fixture

DEFAULT_QUERY = GeometryQuery()


def report(objects: str, query: GeometryQuery = DEFAULT_QUERY) -> GeometryReport:
    data = (HEADER + objects + "\n").encode()
    parsed = parse_osu(data)
    effective = tuple(
        EffectiveObject("circle", hit.start_time_ms, hit.position.x, hit.position.y, 32)
        for hit in parsed.hit_objects
        if isinstance(hit, HitCircle)
    )
    return measure_effective_runs(
        parsed, effective, query, upstream_revision="synthetic", package_version="synthetic"
    )


def test_geometry_measures_wide_fraction_and_turns() -> None:
    wide = report("0,0,0,1,0\n100,0,100,1,0\n0,0,200,1,0\n100,0,300,1,0")
    (run,) = wide.runs
    assert run.transitions_per_second == 10
    assert run.median_spacing_radii == run.max_spacing_radii == 100 / 32
    assert run.wide_fraction == 1
    assert run.median_turn_radians == pytest.approx(3.141592653589793)
    straight = report("0,0,0,1,0\n100,0,100,1,0\n200,0,200,1,0\n300,0,300,1,0")
    assert straight.runs[0].median_turn_radians == 0
    outlier = report("0,0,0,1,0\n10,0,100,1,0\n20,0,200,1,0\n320,0,300,1,0")
    assert outlier.runs[0].median_spacing_radii == 10 / 32
    assert outlier.runs[0].max_spacing_radii == 300 / 32
    assert outlier.runs[0].wide_fraction == pytest.approx(1 / 3)


def test_geometry_query_does_not_combine_separate_runs() -> None:
    objects = "\n".join(
        [f"{i * 10},100,{i * 100},1,0" for i in range(10)]
        + [f"{i * 100},100,{2000 + i * 100},1,0" for i in range(3)]
    )
    result = report(objects, GeometryQuery(min_notes=10, min_median_spacing_radii=2))
    assert result.series_count == 2
    assert result.runs == ()
    stationary = report("10,10,0,1,0\n10,10,100,1,0\n10,10,200,1,0")
    assert stationary.runs[0].median_turn_radians is None


@pytest.fixture
def reference_dll() -> Path:
    dll = os.getenv("OSU_REFERENCE_DLL")
    if not dll:
        pytest.skip("Set OSU_REFERENCE_DLL for the pinned .NET reference")
    return Path(dll)


def test_official_geometry_is_bpm_invariant_but_cs_sensitive(reference_dll: Path) -> None:
    data = fixture("jumps")

    def measure(content: bytes) -> tuple[GeometryRun, ...]:
        return inspect_geometry(content, parse_osu(content), reference_dll, GeometryQuery()).runs

    original = measure(data)
    assert original == measure(data.replace(b"0,500,4", b"0,1000,4"))
    assert (
        measure(data.replace(b"CircleSize:4", b"CircleSize:6"))[0].median_spacing_radii
        > original[0].median_spacing_radii
    )
    assert (
        measure(data.replace(b"CircleSize:4", b"CircleSize:2"))[0].median_spacing_radii
        < original[0].median_spacing_radii
    )
    slower = (
        HEADER + "\n".join(f"{100 + 300 * (i % 2)},100,{1000 + i * 300},1,0" for i in range(12))
    ).encode()
    assert measure(slower)[0].transitions_per_second == original[0].transitions_per_second / 2


def test_official_stacking_changes_spacing_after_slider(reference_dll: Path) -> None:
    data = fixture("slider_transition")
    result = inspect_geometry(data, parse_osu(data), reference_dll, GeometryQuery())
    assert result.total_circles == 3 and result.covered_circle_transitions == 2
    # Two equal raw positions acquire different effective positions through stacking.
    changed = data.replace(b"StackLeniency:0.7", b"StackLeniency:0")
    other = inspect_geometry(changed, parse_osu(changed), reference_dll, GeometryQuery())
    assert result.runs[0].median_spacing_radii != other.runs[0].median_spacing_radii
