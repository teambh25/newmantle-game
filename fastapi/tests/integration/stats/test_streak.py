"""Integration tests: the result-page streak matches the stats page streak.

The streak API counts from Redis first and reads the DB only when the chain
reaches the oldest day of the recent window, while GET /v2/stats always merges
the full DB history with Redis. Both must give the same current_streak.
"""

import datetime

import pytest
import pytest_asyncio
from sqlalchemy.dialects.postgresql import insert

from app.cores.auth import UserIdentity
from app.features.common.redis_keys import RedisOutageKeys, RedisStatKeys
from app.features.common.repository import OutageDateRepository
from app.features.stats.service import StatService
from app.models import OutageDate, UserQuizResult
from tests.integration.helpers import (
    cleanup_guest_stat_keys,
    cleanup_user_stat_keys,
    seed_auth_users,
)

USER = "00000000-0000-0000-0000-0000000000c1"
USER_IDENTITY = UserIdentity(id=USER, is_guest=False)
GUEST = UserIdentity(id="00000000-0000-0000-0000-0000000000c2", is_guest=True)
TODAY = datetime.date(2026, 3, 20)
RECENT = [TODAY - datetime.timedelta(days=i) for i in range(RedisStatKeys.RECENT_DAYS)]


def days_ago(n: int) -> datetime.date:
    return TODAY - datetime.timedelta(days=n)


@pytest_asyncio.fixture(autouse=True)
async def cleanup(redis_client, db_session):
    await cleanup_user_stat_keys(redis_client, [USER], RECENT)
    await cleanup_guest_stat_keys(redis_client, [GUEST.id], RECENT)
    await redis_client.delete(RedisOutageKeys.KEY)
    await seed_auth_users(db_session, [USER])
    yield
    await cleanup_user_stat_keys(redis_client, [USER], RECENT)
    await cleanup_guest_stat_keys(redis_client, [GUEST.id], RECENT)
    await redis_client.delete(RedisOutageKeys.KEY)


@pytest_asyncio.fixture
async def service(repo, db_session, redis_client):
    outage_repo = OutageDateRepository(session=db_session, redis_client=redis_client)
    return StatService(repo, outage_repo, TODAY)


async def write_redis(redis_client, statuses: dict[int, str]):
    for n, status in statuses.items():
        key = RedisStatKeys.from_user_and_date(USER, days_ago(n)).key
        await redis_client.hset(key, mapping={"status": status, "guesses": "1"})


async def write_db(db_session, statuses: dict[int, str]):
    for n, status in statuses.items():
        await db_session.execute(
            insert(UserQuizResult).values(
                user_id=USER,
                quiz_date=days_ago(n),
                status=status,
                guess_count=1,
                hint_count=0,
            )
        )
    await db_session.flush()


async def add_outage(db_session, *dates):
    for d in dates:
        await db_session.execute(insert(OutageDate).values(date=d))
    await db_session.flush()


def all_success(start: int, stop: int) -> dict[int, str]:
    return {n: "SUCCESS" for n in range(start, stop + 1)}


@pytest.mark.asyncio
class TestStreakMatchesOverview:
    async def overview_streak(self, service):
        _, summary = await service.get_overview(USER, days_ago(30))
        return summary.current_streak

    async def test_break_inside_window(self, service, redis_client, db_session):
        # Older DB successes must not leak in once the chain breaks in Redis
        await write_db(db_session, all_success(3, 12))
        await write_redis(redis_client, {0: "SUCCESS", 1: "SUCCESS", 2: "FAIL"})

        streak = await service.get_current_streak(USER_IDENTITY)

        assert streak == 2
        assert streak == await self.overview_streak(service)

    async def test_break_on_window_start(self, service, redis_client, db_session):
        # Not played on the oldest window day: the chain ends there even though
        # the DB has successes right before it
        await write_db(db_session, all_success(7, 12))
        await write_redis(redis_client, all_success(0, 5))

        streak = await service.get_current_streak(USER_IDENTITY)

        assert streak == 6
        assert streak == await self.overview_streak(service)

    async def test_whole_window_continues_in_db(
        self, service, redis_client, db_session
    ):
        await write_db(db_session, {**all_success(7, 9), 10: "FAIL"})
        await write_redis(redis_client, all_success(0, 6))

        streak = await service.get_current_streak(USER_IDENTITY)

        assert streak == 10
        assert streak == await self.overview_streak(service)

    async def test_chain_through_window_continues_in_db(
        self, service, redis_client, db_session
    ):
        # Flushed rows overlap the Redis window; the last day is still in progress
        await write_db(db_session, {**all_success(1, 9), 10: "GIVEUP"})
        await write_redis(redis_client, {0: "FAIL", **all_success(1, 6)})

        streak = await service.get_current_streak(USER_IDENTITY)

        assert streak == 9
        assert streak == await self.overview_streak(service)

    async def test_outage_on_window_start_continues_in_db(
        self, service, redis_client, db_session
    ):
        await add_outage(db_session, days_ago(6))
        await write_db(db_session, {**all_success(7, 8), 9: "FAIL"})
        await write_redis(redis_client, all_success(0, 5))

        streak = await service.get_current_streak(USER_IDENTITY)

        assert streak == 8
        assert streak == await self.overview_streak(service)


@pytest.mark.asyncio
class TestGuestStreak:
    async def test_counts_the_guests_own_redis_records(self, service, redis_client):
        for n in range(3):
            key = RedisStatKeys.from_guest_and_date(GUEST.id, days_ago(n)).key
            await redis_client.hset(key, mapping={"status": "SUCCESS", "guesses": "1"})

        assert await service.get_current_streak(GUEST) == 3
