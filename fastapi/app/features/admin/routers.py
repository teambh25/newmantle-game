import datetime
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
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


@admin_router.get("/debug/error")
async def raise_debug_error():
    """Temporarily raises an error to verify exception logging."""
    raise RuntimeError("Logging verification error")


@admin_router.put("/quizzes", status_code=status.HTTP_200_OK)
async def upsert_quiz(
    request: Request,
    admin_service: AdminService = Depends(get_admin_service),
):
    t0 = time.perf_counter()
    body = await request.body()
    t1 = time.perf_counter()
    quiz = schemas.Quiz.model_validate_json(body)
    t2 = time.perf_counter()
    logger.debug(f"body_read={t1 - t0:.3f}s, pydantic_parse={t2 - t1:.3f}s")

    try:
        await admin_service.upsert_quiz(quiz)
    except exc.QuizValidationError as e:
        logger.error(str(e))
        raise HTTPException(status_code=422, detail=e.msg)
    logger.success(
        f"date={quiz.date} answer={quiz.answer.word} word_count={len(quiz.scores)}"
    )
    return {quiz.date: quiz.answer}


@admin_router.get("/quizzes/answers", status_code=status.HTTP_200_OK)
async def read_all_answers(
    admin_service: AdminService = Depends(get_admin_service),
):
    answers = await admin_service.read_all_answers()
    return answers


@admin_router.delete("/quizzes/{date}", status_code=status.HTTP_200_OK)
async def delete_answer(
    date: datetime.date,
    admin_service: AdminService = Depends(get_admin_service),
):
    try:
        await admin_service.delete_quiz(date)
    except exc.DateNotAllowed as e:
        logger.error(str(e))
        raise HTTPException(status_code=422, detail=e.msg)
    except exc.QuizNotFound as e:
        logger.error(str(e))
        raise HTTPException(status_code=404, detail=e.msg)
    except exc.QuizInconsistentError as e:
        logger.error(str(e))
        raise HTTPException(status_code=500, detail=e.msg)
    logger.success(f"date={date}")


@admin_router.get(
    "/outage-dates",
    status_code=status.HTTP_200_OK,
    response_model=schemas.OutageDateListResp,
)
async def get_outage_dates(
    admin_service: AdminService = Depends(get_admin_service),
):
    dates = await admin_service.get_outage_dates()
    return schemas.OutageDateListResp(outage_dates=dates)


@admin_router.post(
    "/outage-dates",
    status_code=status.HTTP_201_CREATED,
)
async def create_outage_date(
    body: schemas.OutageDateRequest,
    admin_service: AdminService = Depends(get_admin_service),
):
    await admin_service.create_outage_date(body.date)
    logger.success(f"date={body.date}")
    return {"date": body.date}


@admin_router.delete(
    "/outage-dates/{date}",
    status_code=status.HTTP_200_OK,
)
async def delete_outage_date(
    date: datetime.date,
    admin_service: AdminService = Depends(get_admin_service),
):
    try:
        await admin_service.delete_outage_date(date)
    except exc.OutageDateNotFound as e:
        logger.error(str(e))
        raise HTTPException(status_code=404, detail=e.msg)
    logger.success(f"date={date}")
    return {"date": date}


@admin_router.post(
    "/stats/flush",
    status_code=status.HTTP_200_OK,
    response_model=schemas.FlushResponse,
)
async def flush_stats(
    body: schemas.FlushRequest,
    stat_service: StatService = Depends(get_stat_service),
):
    flushed_count, skipped_count = await stat_service.flush_to_db(body.date)
    logger.success(f"date={body.date} flushed={flushed_count} skipped={skipped_count}")
    return schemas.FlushResponse(
        date=body.date,
        flushed_count=flushed_count,
        skipped_count=skipped_count,
    )
