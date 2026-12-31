from pathlib import Path
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from osu_skill_lab.analysis.catalogue_segments import SegmentSnapshot
from osu_skill_lab.api.dependencies import get_session
from osu_skill_lab.application.catalogue import (
    CatalogueFilters,
    CataloguePage,
    MapDetail,
    StyleOverview,
    SyncStatus,
    TagScope,
)
from osu_skill_lab.application.mirror_import import MirrorImportService
from osu_skill_lab.application.sources import MirrorError
from osu_skill_lab.infrastructure import (
    analysis_repository,
    catalogue_repository,
    segment_repository,
)

router = APIRouter(prefix="/lab", tags=["catalogue"])
ASSETS = Path(__file__).resolve().parents[1] / "web"
Session = Annotated[AsyncSession, Depends(get_session)]
AnalysisId = Annotated[int, PathParameter(gt=0, le=2**63 - 1)]


@router.get("", include_in_schema=False)
@router.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(ASSETS / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/sync")
async def sync_status(session: Session, response: Response) -> SyncStatus:
    response.headers["Cache-Control"] = "no-store"
    return await catalogue_repository.sync_status(session)


@router.get("/api/styles")
async def styles(session: Session, scope: TagScope = "model") -> StyleOverview:
    return await catalogue_repository.styles(session, scope)


@router.get("/api/catalogue")
async def catalogue(
    filters: Annotated[CatalogueFilters, Query()], session: Session
) -> CataloguePage:
    try:
        return await catalogue_repository.catalogue(session, filters)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None


@router.get("/api/analyses/{analysis_id}")
async def detail(analysis_id: AnalysisId, session: Session, scope: TagScope = "model") -> MapDetail:
    result = await catalogue_repository.detail(session, analysis_id, scope)
    if result is None:
        raise HTTPException(404, detail="Analysis not found")
    return result


@router.get("/api/analyses/{analysis_id}/segments")
async def timeline(
    analysis_id: AnalysisId,
    session: Session,
    identity_sha256: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> SegmentSnapshot | None:
    record = await analysis_repository.get_analysis(session, analysis_id)
    if record is None:
        raise HTTPException(404, detail="Analysis not found")
    return await segment_repository.current_timeline(
        session,
        record.beatmap.input_id,
        record.parser_version,
        identity_sha256,
    )


@router.get("/api/analyses/{analysis_id}/preview")
async def preview(analysis_id: AnalysisId, request: Request, session: Session) -> Response:
    record = await analysis_repository.get_analysis(session, analysis_id)
    if record is None:
        raise HTTPException(404, detail="Analysis not found")
    identity = record.beatmap
    beatmap_id = (
        identity.osu.beatmap_id
        if identity.osu
        else (identity.sources[0].requested_beatmap_id if identity.sources else None)
    )
    if beatmap_id is None:
        raise HTTPException(404, detail="No verified source for preview")
    # Release the database connection before the network acquisition.
    await session.rollback()
    mirror = cast(MirrorImportService, request.app.state.mirror_import).api
    try:
        resolved = await mirror.resolve_ids([beatmap_id])
        if not resolved.items or resolved.items[0].md5 != identity.md5:
            raise HTTPException(409, detail="Source revision differs from this analysis")
        downloaded = await mirror.download(resolved.items[0], expected_sha256=identity.sha256)
    except MirrorError as exc:
        raise HTTPException(
            429 if exc.retryable else 409,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
        ) from None
    return Response(
        downloaded.data,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
