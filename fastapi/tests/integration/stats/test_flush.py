"""Integration tests for StatRepository.flush_stats.

Data is prepared via direct hset, then flushed to real PostgreSQL.
"""

import datetime

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from app.features.common.redis_keys import RedisStatKeys
from app.features.stats.dto import FlushResult
from app.models import UserQuizResult
from tests.integration.stats.conftest import (
    cleanup_guest_stat_keys,
    cleanup_user_stat_keys,
    seed_auth_users,
)

TEST_USER_A = "00000000-0000-0000-0000-00000000000a"
TEST_USER_B = "00000000-0000-0000-0000-00000000000b"
TEST_USER_C = "00000000-0000-0000-0000-00000000000c"
TEST_DATE = datetime.date(2026, 3, 12)
TEST_DATE_OTHER = datetime.date(2026, 3, 13)
TEST_GUEST_A = "00000000-0000-0000-0000-00000000000d"
TEST_USER_IDS = [TEST_USER_A, TEST_USER_B, TEST_USER_C]


# ---------------------------------------------------------------------------
# Cleanup & helpers
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(autouse=True)
async def cleanup(redis_client, db_session):
    """Clean up Redis keys and seed test users before each test.

    DB cleanup is handled by transaction rollback in the db_session fixture.
    """
    await cleanup_user_stat_keys(
        redis_client, TEST_USER_IDS, [TEST_DATE, TEST_DATE_OTHER]
    )
    await seed_auth_users(db_session, TEST_USER_IDS)
    yield
    await cleanup_user_stat_keys(
        redis_client, TEST_USER_IDS, [TEST_DATE, TEST_DATE_OTHER]
    )


async def _write_stat(redis_client, user_id, date, mapping):
    """Write a stat hash directly to Redis."""
    key = RedisStatKeys.from_user_and_date(user_id, date).key
    await redis_client.hset(key, mapping=mapping)


async def _fetch_db_row(db_session, user_id, quiz_date) -> UserQuizResult | None:
    """Fetch a single row from user_quiz_results."""
    result = await db_session.execute(
        select(UserQuizResult).where(
            UserQuizResult.user_id == user_id,
            UserQuizResult.quiz_date == quiz_date,
        )
    )
    return result.scalar_one_or_none()


async def _fetch_ctid(db_session, user_id, quiz_date) -> str:
    """Fetch the physical row location; it changes whenever the row is rewritten."""
    result = await db_session.execute(
        text(
            "SELECT ctid::text FROM user_quiz_results "
            "WHERE user_id = :user_id AND quiz_date = :quiz_date"
        ),
        {"user_id": user_id, "quiz_date": quiz_date},
    )
    return result.scalar_one()


class TestFlushBasic:
    @pytest.mark.asyncio
    async def test_single_user_flush(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "FAIL", "guesses": "2", "hints": "1"},
        )

        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=1, written=1, skipped=0)
        row = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row is not None
        assert row.status.value == "FAIL"
        assert row.guess_count == 2
        assert row.hint_count == 1

    @pytest.mark.asyncio
    async def test_multiple_users_flush(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "SUCCESS", "guesses": "5", "hints": "2"},
        )
        await _write_stat(
            redis_client,
            TEST_USER_B,
            TEST_DATE,
            {"status": "GIVEUP", "guesses": "3", "hints": "1"},
        )
        await _write_stat(
            redis_client,
            TEST_USER_C,
            TEST_DATE,
            {"status": "FAIL", "guesses": "1"},
        )

        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=3, written=3, skipped=0)
        for uid in [TEST_USER_A, TEST_USER_B, TEST_USER_C]:
            row = await _fetch_db_row(db_session, uid, TEST_DATE)
            assert row is not None

    @pytest.mark.asyncio
    async def test_empty_redis(self, repo):
        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=0, written=0, skipped=0)

    @pytest.mark.asyncio
    async def test_idempotency(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "SUCCESS", "guesses": "3", "hints": "1"},
        )

        first = await repo.flush_stats(TEST_DATE)
        second = await repo.flush_stats(TEST_DATE)

        assert first == FlushResult(flushed=1, written=1, skipped=0)
        # Identical values are read again but not rewritten
        assert second == FlushResult(flushed=1, written=0, skipped=0)
        row = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row is not None
        assert row.status.value == "SUCCESS"
        assert row.guess_count == 3
        assert row.hint_count == 1

    @pytest.mark.asyncio
    async def test_date_isolation(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "FAIL", "guesses": "1"},
        )
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE_OTHER,
            {"status": "SUCCESS", "guesses": "2"},
        )

        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=1, written=1, skipped=0)
        row_flushed = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row_flushed is not None
        row_other = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE_OTHER)
        assert row_other is None

    @pytest.mark.asyncio
    async def test_missing_hints_default_to_zero(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "SUCCESS", "guesses": "1"},
        )

        await repo.flush_stats(TEST_DATE)

        row = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row is not None
        assert row.hint_count == 0

    @pytest.mark.asyncio
    async def test_missing_guesses_default_to_zero(
        self, repo, redis_client, db_session
    ):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "FAIL", "hints": "1"},
        )

        await repo.flush_stats(TEST_DATE)

        row = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row is not None
        assert row.guess_count == 0

    @pytest.mark.asyncio
    async def test_overwrite_existing(self, repo, redis_client, db_session):
        # Pre-insert old record into DB
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "FAIL", "guesses": "1", "hints": "0"},
        )
        await repo.flush_stats(TEST_DATE)

        # Now Redis has updated data
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "SUCCESS", "guesses": "5", "hints": "2"},
        )

        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=1, written=1, skipped=0)
        # Expire cached ORM state to re-read from DB
        db_session.expire_all()
        row = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row is not None
        assert row.status.value == "SUCCESS"
        assert row.guess_count == 5
        assert row.hint_count == 2


class TestFlushSkipsUnchanged:
    @pytest.mark.asyncio
    async def test_unchanged_row_is_not_rewritten(self, repo, redis_client, db_session):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "SUCCESS", "guesses": "3", "hints": "1"},
        )
        await repo.flush_stats(TEST_DATE)
        ctid_before = await _fetch_ctid(db_session, TEST_USER_A, TEST_DATE)

        await repo.flush_stats(TEST_DATE)

        # An UPDATE writes a new row version, which moves the ctid
        assert await _fetch_ctid(db_session, TEST_USER_A, TEST_DATE) == ctid_before

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ({"hints": "2"}, ("FAIL", 3, 2)),
            ({"guesses": "4"}, ("FAIL", 4, 1)),
            ({"status": "SUCCESS"}, ("SUCCESS", 3, 1)),
        ],
        ids=["hint_count", "guess_count", "status"],
    )
    async def test_single_field_change_is_updated(
        self, repo, redis_client, db_session, change, expected
    ):
        await _write_stat(
            redis_client,
            TEST_USER_A,
            TEST_DATE,
            {"status": "FAIL", "guesses": "3", "hints": "1"},
        )
        await _write_stat(
            redis_client,
            TEST_USER_B,
            TEST_DATE,
            {"status": "FAIL", "guesses": "2", "hints": "0"},
        )
        await repo.flush_stats(TEST_DATE)
        ctid_b_before = await _fetch_ctid(db_session, TEST_USER_B, TEST_DATE)

        # Only one field of user A changes; user B stays identical
        await _write_stat(redis_client, TEST_USER_A, TEST_DATE, change)

        result = await repo.flush_stats(TEST_DATE)

        assert result == FlushResult(flushed=2, written=1, skipped=0)
        db_session.expire_all()
        row_a = await _fetch_db_row(db_session, TEST_USER_A, TEST_DATE)
        assert row_a is not None
        assert (row_a.status.value, row_a.guess_count, row_a.hint_count) == expected

        # User B keeps its values and is not rewritten
        row_b = await _fetch_db_row(db_session, TEST_USER_B, TEST_DATE)
        assert row_b is not None
        assert (row_b.status.value, row_b.guess_count, row_b.hint_count) == (
            "FAIL",
            2,
            0,
        )
        assert await _fetch_ctid(db_session, TEST_USER_B, TEST_DATE) == ctid_b_before


class TestFlushExcludesGuest:
    @pytest_asyncio.fixture(autouse=True)
    async def cleanup(self, redis_client):
        await cleanup_guest_stat_keys(redis_client, [TEST_GUEST_A], [TEST_DATE])
        yield
        await cleanup_guest_stat_keys(redis_client, [TEST_GUEST_A], [TEST_DATE])

    @pytest.mark.asyncio
    async def test_guest_key_not_flushed_to_db(self, repo, redis_client, db_session):
        guest_key = RedisStatKeys.from_guest_and_date(TEST_GUEST_A, TEST_DATE).key
        await redis_client.hset(
            guest_key, mapping={"status": "SUCCESS", "guesses": "2", "hints": "0"}
        )

        result = await repo.flush_stats(TEST_DATE)

        assert result.flushed == 0
        row = await _fetch_db_row(db_session, TEST_GUEST_A, TEST_DATE)
        assert row is None
        assert await redis_client.exists(guest_key) == 1
