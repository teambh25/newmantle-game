import datetime

import redis.asyncio as redis
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

import app.utils as utils
from app.cores.sqlite import QUIZ_DIR
from app.dependencies.database import get_db_session
from app.dependencies.redis import get_redis_client
from app.features.admin.quiz_file_repo import QuizFileRepo
from app.features.admin.service import AdminService
from app.features.common.quiz_db import QuizConnections
from app.features.common.repository import OutageDateRepository
from app.features.game.repository import GameRepo
from app.features.game.v2.service import GameServiceV2
from app.features.stats.repository import StatRepository
from app.features.stats.service import StatService

# ── Repositories ──────────────────────────────────────────────


def get_outage_repo(
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis.Redis = Depends(get_redis_client),
) -> OutageDateRepository:
    return OutageDateRepository(session, redis_client)


def get_quiz_file_repo() -> QuizFileRepo:
    return QuizFileRepo(QUIZ_DIR)


def get_quiz_connections(req: Request) -> QuizConnections:
    return req.app.state.quiz_connections


def get_game_repo(
    conns: QuizConnections = Depends(get_quiz_connections),
) -> GameRepo:
    return GameRepo(conns)


def get_stat_repo(
    session: AsyncSession = Depends(get_db_session),
    redis_client: redis.Redis = Depends(get_redis_client),
) -> StatRepository:
    return StatRepository(session, redis_client)


# ── Services ─────────────────────────────────────────────────


def get_admin_service(
    outage_repo: OutageDateRepository = Depends(get_outage_repo),
    quiz_file_repo: QuizFileRepo = Depends(get_quiz_file_repo),
    today: datetime.date = Depends(utils.get_today_date),
):
    return AdminService(
        outage_repo=outage_repo,
        quiz_file_repo=quiz_file_repo,
        today=today,
    )


def get_game_service_v2(
    game_repo: GameRepo = Depends(get_game_repo),
    today: datetime.date = Depends(utils.get_today_date),
):
    return GameServiceV2(game_repo, today)


def get_stat_service(
    repo: StatRepository = Depends(get_stat_repo),
    outage_repo: OutageDateRepository = Depends(get_outage_repo),
    today: datetime.date = Depends(utils.get_today_date),
) -> StatService:
    return StatService(repo, outage_repo, today)
