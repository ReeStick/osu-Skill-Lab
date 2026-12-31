"""Store the compact experiment in the existing model-specific tag projection."""

from collections.abc import Mapping
from math import isfinite

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.skill_trial import trial_roles
from osu_skill_lab.application.skill_profile import trial_leaders_id, trial_model_id
from osu_skill_lab.infrastructure.catalogue_repository import public_catalogue
from osu_skill_lab.infrastructure.models import AnalysisResult, BeatmapInput, TagPrediction


async def save_trial(
    session: AsyncSession,
    model_id: str,
    results: Mapping[str, Mapping[str, float]],
    eligible: Mapping[str, set[str]],
) -> int:
    """Save only current public, exact inputs. The caller owns the transaction."""
    if model_id != trial_model_id() or not results or results.keys() != eligible.keys():
        raise ValueError("Wrong or empty trial")
    query = (
        public_catalogue()
        .with_only_columns(AnalysisResult.id, BeatmapInput.source_sha256)
        .where(BeatmapInput.source_sha256.in_([bytes.fromhex(k) for k in results]))
    )
    inputs = (await session.execute(query)).all()
    if len(inputs) != len(results) or {sha.hex() for _, sha in inputs} != results.keys():
        raise ValueError("Missing or ambiguous trial inputs")
    primary_id = trial_leaders_id()
    rows = []
    for aid, sha in inputs:
        scores = results[sha.hex()]
        if any(not isfinite(v) or not 0 <= v <= 1 for v in scores.values()):
            raise ValueError("Invalid trial score")
        roles = trial_roles(scores, eligible[sha.hex()])
        # Persist the two explicit sets under separate versioned IDs. A secondary
        # restriction cannot be reconstructed from the magnitude alone.
        for projection, accepted in (
            (model_id, {"primary", "secondary"}),
            (primary_id, {"primary"}),
        ):
            names = sorted(k for k in scores if roles[k] in accepted)
            rows.append(
                dict(
                    analysis_id=aid,
                    model_id=projection,
                    tags=names,
                    scores=[scores[k] for k in names],
                )
            )
    written = await session.scalars(
        insert(TagPrediction)
        .values(rows)
        .on_conflict_do_nothing()
        .returning(TagPrediction.analysis_id)
    )
    # Never silently reuse a different projection under the same identity.
    current = await session.scalars(
        select(TagPrediction).where(
            TagPrediction.model_id.in_([model_id, primary_id]),
            TagPrediction.analysis_id.in_([aid for aid, _ in inputs]),
        )
    )
    stored = {(r.analysis_id, r.model_id): (r.tags, r.scores) for r in current}
    if any(stored[r["analysis_id"], r["model_id"]] != (r["tags"], r["scores"]) for r in rows):
        raise ValueError("Trial identity conflict")
    return len(set(written.all()))
