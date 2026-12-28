"""Integration tests for StatRepository query methods.

Data is prepared via direct hset (not record methods) to test parsing independently.
"""

import datetime

import pytest
import pytest_asyncio
from sqlalchemy.dialects.postgresql import insert

from app.features.common.redis_keys import RedisStatKeys
from app.features.stats.dto import QuizResultEntry
from app.models import UserQuizResult
from tests.integration.helpers import cleanup_user_stat_keys, seed_auth_users

TEST_USER_A = "00000000-0000-0000-0000-00000000000a"
TEST_DATE = datetime.date(2026, 3, 12)


class TestFetchStat:
    @pytest_asyncio.fixture(autouse=True)
    async def cleanup_keys(self, redis_client):
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], [TEST_DATE])
        yield
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], [TEST_DATE])

    @pytest.mark.asyncio
    async def test_full_fields(self, redis_repo, redis_client):
        key = RedisStatKeys.from_user_and_date(TEST_USER_A, TEST_DATE).key
        await redis_client.hset(
            key, mapping={"status": "FAIL", "guesses": "2", "hints": "1"}
        )

        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result == QuizResultEntry(status="FAIL", guess_count=2, hint_count=1)

    @pytest.mark.asyncio
    async def test_success(self, redis_repo, redis_client):
        key = RedisStatKeys.from_user_and_date(TEST_USER_A, TEST_DATE).key
        await redis_client.hset(
            key, mapping={"status": "SUCCESS", "guesses": "3", "hints": "2"}
        )

        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result == QuizResultEntry(status="SUCCESS", guess_count=3, hint_count=2)

    @pytest.mark.asyncio
    async def test_no_record_returns_none(self, redis_repo):
        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result is None

    @pytest.mark.asyncio
    async def test_missing_hint_defaults_to_zero(self, redis_repo, redis_client):
        key = RedisStatKeys.from_user_and_date(TEST_USER_A, TEST_DATE).key
        await redis_client.hset(key, mapping={"status": "SUCCESS", "guesses": "1"})

        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result == QuizResultEntry(status="SUCCESS", guess_count=1, hint_count=0)

    @pytest.mark.asyncio
    async def test_missing_guess_defaults_to_zero(self, redis_repo, redis_client):
        key = RedisStatKeys.from_user_and_date(TEST_USER_A, TEST_DATE).key
        await redis_client.hset(key, mapping={"status": "FAIL", "hints": "1"})

        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result == QuizResultEntry(status="FAIL", guess_count=0, hint_count=1)

    @pytest.mark.asyncio
    async def test_missing_all_counts_default_to_zero(self, redis_repo, redis_client):
        key = RedisStatKeys.from_user_and_date(TEST_USER_A, TEST_DATE).key
        await redis_client.hset(key, mapping={"status": "GIVEUP"})

        result = await redis_repo.fetch_stat(TEST_USER_A, False, TEST_DATE)

        assert result == QuizResultEntry(status="GIVEUP", guess_count=0, hint_count=0)


# The recent window covers RECENT_DAYS days ending at TEST_DATE
WINDOW = [
    TEST_DATE - datetime.timedelta(days=i) for i in range(RedisStatKeys.RECENT_DAYS)
]
WINDOW_START = WINDOW[-1]
BEFORE_WINDOW = WINDOW_START - datetime.timedelta(days=1)
AFTER_WINDOW = TEST_DATE + datetime.timedelta(days=1)
AROUND_WINDOW = [AFTER_WINDOW, *WINDOW, BEFORE_WINDOW]


async def write_redis(redis_client, d, status):
    key = RedisStatKeys.from_user_and_date(TEST_USER_A, d).key
    await redis_client.hset(key, mapping={"status": status, "guesses": "1"})


async def write_db(db_session, d, status):
    await db_session.execute(
        insert(UserQuizResult).values(
            user_id=TEST_USER_A, quiz_date=d, status=status, guess_count=1, hint_count=0
        )
    )
    await db_session.flush()


class TestFetchRecentResults:
    @pytest_asyncio.fixture(autouse=True)
    async def cleanup_keys(self, redis_client):
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], AROUND_WINDOW)
        yield
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], AROUND_WINDOW)

    @pytest.mark.asyncio
    async def test_returns_only_the_recent_window(self, redis_repo, redis_client):
        # Both edges: the start date and end date are in, one day past each is out
        for d in AROUND_WINDOW:
            await write_redis(redis_client, d, "SUCCESS")

        recent = await redis_repo.fetch_recent_results(TEST_USER_A, False, TEST_DATE)

        assert set(recent.results) == set(WINDOW)
        assert recent.start_date == WINDOW_START

    @pytest.mark.asyncio
    async def test_no_records(self, redis_repo):
        recent = await redis_repo.fetch_recent_results(TEST_USER_A, False, TEST_DATE)

        assert recent.results == {}
        assert recent.start_date == WINDOW_START


class TestFetchFullResults:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, redis_client, db_session):
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], WINDOW)
        await seed_auth_users(db_session, [TEST_USER_A])
        yield
        await cleanup_user_stat_keys(redis_client, [TEST_USER_A], WINDOW)

    @pytest.mark.asyncio
    async def test_redis_overrides_stale_db_row(self, repo, redis_client, db_session):
        # The DB lags behind Redis until the next flush
        await write_db(db_session, TEST_DATE, "FAIL")
        await write_redis(redis_client, TEST_DATE, "SUCCESS")
        await write_db(db_session, BEFORE_WINDOW, "GIVEUP")

        recent = await repo.fetch_recent_results(TEST_USER_A, False, TEST_DATE)
        full = await repo.fetch_full_results(TEST_USER_A, recent)

        assert {d: e.status for d, e in full.items()} == {
            TEST_DATE: "SUCCESS",
            BEFORE_WINDOW: "GIVEUP",
        }
