"""Integration tests for scripts/restore_recent_stats.py.

Reads count Redis as the source of the recent window, so after a Redis data
loss the records already flushed to the DB must be put back, without touching
keys written since the recovery. The script lives outside the server code, so
the scenario test reads back through the server's StatService to catch any
mismatch between what the script writes and what the server reads.
"""

import datetime

import pytest
import pytest_asyncio
from sqlalchemy.dialects.postgresql import insert

from app.cores.auth import UserIdentity
from app.features.common.redis_keys import RedisOutageKeys, RedisStatKeys
from app.features.common.repository import OutageDateRepository
from app.features.stats.repository import StatRepository
from app.features.stats.service import StatService
from app.models import UserQuizResult
from scripts.restore_recent_stats import restore_recent_stats
from tests.integration.helpers import cleanup_user_stat_keys, seed_auth_users

USER_A = "00000000-0000-0000-0000-0000000000d1"
USER_B = "00000000-0000-0000-0000-0000000000d2"
TODAY = datetime.date(2026, 3, 20)
WINDOW = [TODAY - datetime.timedelta(days=i) for i in range(RedisStatKeys.RECENT_DAYS)]
OLDER = [WINDOW[-1] - datetime.timedelta(days=i) for i in range(1, 6)]


def days_ago(n: int) -> datetime.date:
    return TODAY - datetime.timedelta(days=n)


def key(user_id, d):
    return RedisStatKeys.from_user_and_date(user_id, d).key


@pytest_asyncio.fixture(autouse=True)
async def cleanup(redis_client, db_session):
    dates = [*WINDOW, *OLDER]
    await cleanup_user_stat_keys(redis_client, [USER_A, USER_B], dates)
    await redis_client.delete(RedisOutageKeys.KEY)
    await seed_auth_users(db_session, [USER_A, USER_B])
    yield
    await cleanup_user_stat_keys(redis_client, [USER_A, USER_B], dates)
    await redis_client.delete(RedisOutageKeys.KEY)


async def write_db(db_session, user_id, d, status, guesses=1, hints=0):
    await db_session.execute(
        insert(UserQuizResult).values(
            user_id=user_id,
            quiz_date=d,
            status=status,
            guess_count=guesses,
            hint_count=hints,
        )
    )
    await db_session.flush()


@pytest.mark.asyncio
class TestRestoreRecentStats:
    async def test_db_records_appear_in_redis(self, redis_client, db_session):
        await write_db(db_session, USER_A, days_ago(0), "SUCCESS", guesses=5, hints=2)
        await write_db(db_session, USER_B, days_ago(6), "GIVEUP", guesses=3)

        await restore_recent_stats(db_session, redis_client, TODAY)

        assert await redis_client.hgetall(key(USER_A, days_ago(0))) == {
            "status": "SUCCESS",
            "guesses": "5",
            "hints": "2",
        }
        assert (await redis_client.hgetall(key(USER_B, days_ago(6))))[
            "status"
        ] == "GIVEUP"

    async def test_existing_key_is_not_overwritten(self, redis_client, db_session):
        # Written after the recovery, so it is newer than the DB row
        await redis_client.hset(
            key(USER_A, TODAY), mapping={"status": "SUCCESS", "guesses": "4"}
        )
        await write_db(db_session, USER_A, TODAY, "FAIL", guesses=2)

        await restore_recent_stats(db_session, redis_client, TODAY)

        assert await redis_client.hgetall(key(USER_A, TODAY)) == {
            "status": "SUCCESS",
            "guesses": "4",
        }

    async def test_running_twice_gives_same_state(self, redis_client, db_session):
        await write_db(db_session, USER_A, days_ago(1), "SUCCESS")
        await write_db(db_session, USER_A, days_ago(2), "FAIL")

        await restore_recent_stats(db_session, redis_client, TODAY)
        first = {d: await redis_client.hgetall(key(USER_A, d)) for d in WINDOW}
        await restore_recent_stats(db_session, redis_client, TODAY)
        second = {d: await redis_client.hgetall(key(USER_A, d)) for d in WINDOW}

        assert first == second

    async def test_restored_key_expires_like_a_recorded_key(
        self, redis_client, db_session
    ):
        # A key without TTL would stay forever and fill Redis memory
        await write_db(db_session, USER_A, days_ago(3), "SUCCESS")

        await restore_recent_stats(db_session, redis_client, TODAY)

        ttl = await redis_client.ttl(key(USER_A, days_ago(3)))
        window_seconds = RedisStatKeys.RECENT_DAYS * 24 * 60 * 60
        assert window_seconds < ttl <= RedisStatKeys(key="").ttl

    async def test_result_counts_keys_present_after_restore(
        self, redis_client, db_session
    ):
        await redis_client.hset(key(USER_A, TODAY), mapping={"status": "FAIL"})
        await write_db(db_session, USER_A, TODAY, "FAIL")
        await write_db(db_session, USER_B, days_ago(1), "SUCCESS")
        await write_db(db_session, USER_B, OLDER[0], "SUCCESS")  # outside window

        # (DB records in window, keys written, keys found in Redis afterwards)
        assert await restore_recent_stats(db_session, redis_client, TODAY) == (2, 1, 2)


@pytest.mark.asyncio
class TestStreakAfterRestore:
    async def test_streak_is_back_after_redis_loss(self, db_session, redis_client):
        # Flushed history up to yesterday; Redis was lost and is empty
        for n in range(1, 10):
            await write_db(db_session, USER_A, days_ago(n), "SUCCESS")
        await write_db(db_session, USER_A, days_ago(10), "FAIL")
        service = StatService(
            StatRepository(session=db_session, redis_client=redis_client),
            OutageDateRepository(session=db_session, redis_client=redis_client),
            TODAY,
        )
        identity = UserIdentity(id=USER_A, is_guest=False)
        assert await service.get_current_streak(identity) == 0  # broken before restore

        await restore_recent_stats(db_session, redis_client, TODAY)

        assert await service.get_current_streak(identity) == 9
        _, summary = await service.get_overview(USER_A, days_ago(30))
        assert summary.current_streak == 9
