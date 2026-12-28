"""Integration tests: finished games are added to the per-date counts."""

import datetime

import pytest
import pytest_asyncio

from app.features.common.redis_keys import RedisDailyCountKeys
from app.features.stats.dto import DailyCounts
from tests.integration.helpers import (
    cleanup_daily_counts,
    cleanup_guest_stat_keys,
    cleanup_user_stat_keys,
)

USER_A = "00000000-0000-0000-0000-0000000000d1"
USER_B = "00000000-0000-0000-0000-0000000000d2"
GUEST = "00000000-0000-0000-0000-0000000000d3"
DATE = datetime.date(2026, 5, 10)
OTHER_DATE = datetime.date(2026, 5, 11)
DATES = [DATE, OTHER_DATE]


async def cleanup(redis_client):
    await cleanup_user_stat_keys(redis_client, [USER_A, USER_B], DATES)
    await cleanup_guest_stat_keys(redis_client, [GUEST], DATES)
    await cleanup_daily_counts(redis_client, DATES)


@pytest_asyncio.fixture(autouse=True)
async def clean_keys(redis_client):
    await cleanup(redis_client)
    yield
    await cleanup(redis_client)


async def solve(repo, subject_id, wrong_guesses=0, is_guest=False):
    for _ in range(wrong_guesses):
        await repo.record_guess(subject_id, is_guest, DATE, is_correct=False)
    await repo.record_guess(subject_id, is_guest, DATE, is_correct=True)


@pytest.mark.asyncio
class TestDailyCounts:
    async def test_members_and_guests_are_counted_together(self, redis_repo):
        await solve(redis_repo, USER_A, wrong_guesses=2)
        await solve(redis_repo, GUEST, wrong_guesses=2, is_guest=True)
        await redis_repo.record_giveup(USER_B, False, DATE)

        assert await redis_repo.fetch_daily_counts(DATE) == DailyCounts(
            guess_counts={3: 2}, solved=2, giveups=1
        )

    async def test_unfinished_games_are_not_counted(self, redis_repo):
        await redis_repo.record_guess(USER_A, False, DATE, is_correct=False)
        await redis_repo.record_hint(USER_A, False, DATE)

        assert await redis_repo.fetch_daily_counts(DATE) is None

    async def test_actions_after_the_end_are_not_counted(self, redis_repo):
        await solve(redis_repo, USER_A)
        await solve(redis_repo, USER_A)
        await redis_repo.record_giveup(USER_A, False, DATE)
        await redis_repo.record_giveup(USER_B, False, DATE)
        await solve(redis_repo, USER_B)

        assert await redis_repo.fetch_daily_counts(DATE) == DailyCounts(
            guess_counts={1: 1}, solved=1, giveups=1
        )

    async def test_dates_are_counted_separately(self, redis_repo):
        await solve(redis_repo, USER_A)

        assert await redis_repo.fetch_daily_counts(OTHER_DATE) is None

    async def test_solve_order_follows_the_order_of_solving(self, redis_repo):
        await redis_repo.record_giveup(USER_B, False, DATE)  # takes no number
        await solve(redis_repo, USER_A, wrong_guesses=5)
        await solve(redis_repo, GUEST, is_guest=True)

        first = await redis_repo.fetch_stat(USER_A, False, DATE)
        second = await redis_repo.fetch_stat(GUEST, True, DATE)
        assert (first.solve_order, second.solve_order) == (1, 2)

    async def test_linking_keeps_the_order_and_does_not_count_again(self, redis_repo):
        await solve(redis_repo, GUEST, is_guest=True)
        before = await redis_repo.fetch_daily_counts(DATE)

        await redis_repo.link_guest_stats(USER_A, GUEST, DATE)

        linked = await redis_repo.fetch_stat(USER_A, False, DATE)
        assert linked.solve_order == 1
        assert await redis_repo.fetch_daily_counts(DATE) == before

    @pytest.mark.parametrize("first_finish", ["solve", "giveup"])
    async def test_ttl_covers_the_playable_days_and_is_not_extended(
        self, redis_repo, redis_client, first_finish
    ):
        if first_finish == "solve":
            await solve(redis_repo, USER_A)
        else:
            await redis_repo.record_giveup(USER_A, False, DATE)
        key = RedisDailyCountKeys.from_date(DATE).key
        two_days = 2 * 24 * 60 * 60
        assert two_days < await redis_client.ttl(key) <= two_days + 60 * 60

        await redis_client.expire(key, 100)
        await solve(redis_repo, USER_B)
        assert await redis_client.ttl(key) <= 100
