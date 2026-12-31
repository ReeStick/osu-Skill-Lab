"""Inspect a single v14 NoMod input, without any catalogue writes."""

from dataclasses import asdict
from pathlib import Path

from osu_skill_lab.analysis import (
    skill_candidates,
    skill_demands,
    skill_trial,
    tech,
    tech_macro,
    visual_context,
)
from osu_skill_lab.analysis import skill_profile as sp
from osu_skill_lab.analysis.difficulty import canonical_sha256
from osu_skill_lab.analysis.gameplay import measure_gameplay
from osu_skill_lab.analysis.map_skills import MIN_NOTES
from osu_skill_lab.analysis.models import ParsedBeatmap, Spinner
from osu_skill_lab.analysis.pattern_candidates import PatternSpan
from osu_skill_lab.analysis.skill_patterns import (
    NINE_WITH_BURSTS,
    catalogue_patterns,
    retain_nine_note_bursts,
)
from osu_skill_lab.application.segment_preparation import segment_configuration
from osu_skill_lab.infrastructure import reference_geometry as ref
from osu_skill_lab.infrastructure.difficulty_engine import calculate_strain_profile
from osu_skill_lab.infrastructure.reference_geometry import inspect_gameplay


def trial_model_id() -> str:
    return canonical_sha256(
        dict(
            segment=segment_configuration(),
            profile=sp.VERSION,
            candidates=skill_candidates.VERSION,
            trial=skill_trial.VERSION,
            demands=skill_demands.VERSION,
            tags=skill_trial.TAGS,
            tech=tech.VERSION,
            macro=tech_macro.VERSION,
            rule=asdict(tech_macro.RULE),
            visual=visual_context.VERSION,
        )
    ).hex()


def trial_leaders_id() -> str:
    """Matching primary-only projection, in the same transaction as the full one."""
    return canonical_sha256(dict(trial=trial_model_id(), role="primary")).hex()


def inspect_skills(
    data: bytes,
    beatmap: ParsedBeatmap,
    reference_dll: Path,
    compare_nine: bool = False,
    *,
    experimental: bool = False,
) -> dict[str, object]:
    if experimental:
        geom, engine, paths = ref.decode_skill_geometry(data, beatmap, reference_dll)
        gameplay = measure_gameplay(
            beatmap,
            geom,
            engine,
            upstream_revision=ref.UPSTREAM_REVISION,
            package_version=ref.PACKAGE_VERSION,
        )
    else:
        gameplay = inspect_gameplay(data, beatmap, reference_dll)
    profile = calculate_strain_profile(data, beatmap)
    objects = beatmap.hit_objects
    times = tuple(o.start_time_ms for o in objects)
    heads = sum(not isinstance(o, Spinner) for o in objects)
    config = dict(
        segment_configuration(),
        profile_version=sp.VERSION,
        peak_ms=sp.PEAK_MS,
        active=sp.ACTIVE,
        compare_nine=compare_nine,
    )
    if experimental:
        visual = visual_context.measure_visual_context(
            beatmap,
            paths,
            None,
            upstream_revision=ref.UPSTREAM_REVISION,
            package_version=ref.PACKAGE_VERSION,
        )
        macro = tech_macro.compare_tech(gameplay, geom, profile).macro_tech
        config.update(
            trial_model_id=trial_model_id(),
            candidates=skill_candidates.VERSION,
            macro=macro.configuration,
            visual=visual.algorithm_version,
        )
    if compare_nine:
        config["burst_variant"] = NINE_WITH_BURSTS
    result: dict[str, object] = dict(
        source_sha256=beatmap.source_sha256,
        parser_version=beatmap.parser_version,
        version=sp.VERSION,
        configuration_sha256=canonical_sha256(config).hex(),
        peak_ms=sp.PEAK_MS,
        active_tags=tuple(sp.ACTIVE),
    )

    def candidates(nine: bool) -> tuple[PatternSpan, ...]:
        patterns = catalogue_patterns(beatmap, gameplay, nine_note_streams=nine)
        return tuple(
            s
            for s in patterns.spans
            if s.note_count >= MIN_NOTES
            and s.note_count == s.end_index - s.start_index + 1
            and not any(isinstance(o, Spinner) for o in objects[s.start_index : s.end_index + 1])
        )

    def classify(spans: tuple[PatternSpan, ...]) -> list[dict[str, object]]:
        return [asdict(r) for r in sp.classify(times, heads, spans, profile)]

    baseline = candidates(False)
    families = sp.classify(times, heads, baseline, profile)
    result["families"] = [asdict(r) for r in families]
    result["distribution"] = asdict(sp.distribution(times, baseline, profile))
    if compare_nine:
        nine = candidates(True)
        result["experimental_nine"] = classify(nine)
        result["burst_variant"] = NINE_WITH_BURSTS
        result["experimental_nine_with_bursts"] = classify(retain_nine_note_bursts(baseline, nine))
    if experimental:
        measures = skill_candidates.measure(beatmap, gameplay, geom, paths, visual.heads, profile)
        result["candidate_roles"] = skill_candidates.candidate_roles(families, measures)
        result["candidate_version"] = skill_candidates.VERSION
        result["candidate_tags"] = skill_candidates.NAMES
        result["candidate_evidence"] = [asdict(m) for m in measures]
        result["tech"] = {
            "version": tech_macro.VERSION,
            "is_candidate": macro.is_candidate,
            "difficulty_share": macro.difficulty_share,
            "windows": macro.matching_windows,
        }
        compact = skill_demands.measure(
            gameplay,
            visual.heads,
            beatmap.difficulty.circle_size,
            times,
            profile,
            geom,
            beatmap.timing_points,
        )
        scores = {f.tag: f.difficulty_share for f in families}
        eligible = set(scores) | {m.tag for m in compact if m.eligible}
        scores.update({m.tag: m.share for m in compact})
        if macro.is_candidate:
            scores["tech"] = macro.difficulty_share
            eligible.add("tech")
        steady = skill_trial.consistency(times, profile)
        patterns = skill_trial.repetition(gameplay.transitions)
        if steady and steady.qualifies:
            scores["consistency"] = steady.steady_fraction
            if patterns.qualifies:
                eligible.add("consistency")
        result["trial"] = dict(
            model_id=trial_model_id(),
            version=skill_trial.VERSION,
            roles=skill_trial.trial_roles(scores, eligible),
            eligible=sorted(eligible),
            scores=scores,
            repetition=asdict(patterns),
            consistency=asdict(steady) if steady else None,
            evidence=[asdict(m) for m in compact],
        )
    return result
