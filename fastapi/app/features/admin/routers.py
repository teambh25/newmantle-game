from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger

import app.exceptions as exc
import app.schemas as schemas
from app.cores.auth import authenticate_admin
from app.dependencies import get_admin_service, get_stat_service
from app.features.admin.service import AdminService
from app.features.stats.service import StatService

admin_router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(authenticate_admin)],
)


@admin_router.get("/quizzes", status_code=status.HTTP_200_OK)
def read_quizzes(
    admin_service: AdminService = Depends(get_admin_service),
):
    """List the quizzes stored as files, from yesterday onward.

    Returns 500 naming the date of a file the game could not read, so the
    uploader can check an upload by calling this right after it. Declared
    with def because listing and opening the files is blocking I/O, so
    FastAPI runs the whole request in its thread pool.
    """
    try:
        return admin_service.read_quizzes()
    except exc.QuizInconsistentError as e:
        logger.error(str(e))
        raise HTTPException(status_code=500, detail=e.msg)


@admin_router.post(
    "/outage-dates/refresh",
    status_code=status.HTTP_200_OK,
    response_model=schemas.OutageDateListResp,
)
async def refresh_outage_dates(
    admin_service: AdminService = Depends(get_admin_service),
):
    dates = await admin_service.refresh_outage_dates()
    logger.success(f"outage_dates={[str(d) for d in dates]}")
    return schemas.OutageDateListResp(outage_dates=dates)


@admin_router.post(
    "/stats/flush",
    status_code=status.HTTP_200_OK,
    response_model=schemas.FlushResponse,
)
async def flush_stats(
    body: schemas.FlushRequest,
    stat_service: StatService = Depends(get_stat_service),
):
    result = await stat_service.flush_to_db(body.date)
    logger.success(
        f"date={body.date} flushed={result.flushed} "
        f"written={result.written} skipped={result.skipped}"
    )
    return schemas.FlushResponse(
        date=body.date,
        flushed_count=result.flushed,
        skipped_count=result.skipped,
    )
