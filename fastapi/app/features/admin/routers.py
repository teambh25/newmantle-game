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


@admin_router.get("/quizzes", status_code=status.HTTP_200_OK)
async def read_quizzes(
    admin_service: AdminService = Depends(get_admin_service),
):
    """List the quizzes stored as files, from yesterday onward.

    Returns 500 naming the date of a file the game could not read, so the
    uploader can check an upload by calling this right after it.
    """
    try:
        return await admin_service.read_quizzes()
    except exc.QuizInconsistentError as e:
        logger.error(str(e))
        raise HTTPException(status_code=500, detail=e.msg)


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
