import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, status

import app.exceptions as exc
from app.cores.auth import UserIdentity, get_current_subject, get_current_user
from app.dependencies import get_stat_service
from app.features.stats.service import StatService
from app.schemas.stats import (
    DailyResultResp,
    StatDailyResp,
    StatLinkReq,
    StatOverviewResp,
    StatStreakResp,
    UserType,
)

stats_router = APIRouter(prefix="/v2/stats", tags=["Stats"])


@stats_router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=StatOverviewResp,
)
async def get_stats_overview(
    start_date: datetime.date,
    stat_service: StatService = Depends(get_stat_service),
    user_id: str = Depends(get_current_user),
):
    # end_date is no longer accepted: the server's today is the end of the range.
    # Clients that still send it keep working because undeclared query
    # parameters are ignored.
    try:
        calendar, summary = await stat_service.get_overview(user_id, start_date)
        return StatOverviewResp(calendar=calendar, summary=summary)
    except exc.InvalidDateRange as e:
        raise HTTPException(status_code=400, detail=str(e))


@stats_router.get(
    "/streak",
    status_code=status.HTTP_200_OK,
    response_model=StatStreakResp,
)
async def get_streak(
    stat_service: StatService = Depends(get_stat_service),
    identity: UserIdentity = Depends(get_current_subject),
):
    # No date parameter: the streak is counted up to the server's today (KST).
    # Dependency failures are left to the global handler (500); the client
    # hides the streak on any error.
    current_streak = await stat_service.get_current_streak(identity)
    return StatStreakResp(current_streak=current_streak)


@stats_router.get(
    "/daily/{date}",
    status_code=status.HTTP_200_OK,
    response_model=DailyResultResp,
)
async def get_daily_result(
    date: datetime.date,
    stat_service: StatService = Depends(get_stat_service),
    identity: UserIdentity = Depends(get_current_subject),
):
    try:
        return await stat_service.get_daily_result(identity, date)
    except exc.StatNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))


@stats_router.get(
    "/{user_type}/{subject_id}/{date}",
    status_code=status.HTTP_200_OK,
    response_model=StatDailyResp,
)
async def get_stats_daily(
    user_type: UserType,
    subject_id: uuid.UUID,
    date: datetime.date,
    stat_service: StatService = Depends(get_stat_service),
):
    try:
        stat = await stat_service.get_daily(subject_id, user_type, date)
        return StatDailyResp(
            date=date,
            status=stat.status,
            guess_count=stat.guess_count,
            hint_count=stat.hint_count,
        )
    except exc.StatNotFound as e:
        raise HTTPException(status_code=404, detail=str(e))


@stats_router.post(
    "/link",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def link_guest_stats(
    req: StatLinkReq,
    stat_service: StatService = Depends(get_stat_service),
    user_id: str = Depends(get_current_user),
):
    await stat_service.link_guest_stats(user_id, req.guest_id)
