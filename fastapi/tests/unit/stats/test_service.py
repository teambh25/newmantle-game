import datetime

import pytest

import app.exceptions as exc
from app.cores.auth import UserIdentity
from app.features.stats.dto import RecentResults
from app.features.stats.service import StatService
from tests.unit.stats.conftest import make_entry

USER = UserIdentity(id="user-123", is_guest=False)
DATE = datetime.date(2025, 6, 15)


@pytest.fixture
def stat_service(mocker):
    stat_repo = mocker.AsyncMock()
    outage_repo = mocker.AsyncMock()
    today = DATE
    return StatService(stat_repo, outage_repo, today)


@pytest.mark.asyncio
class TestGetOverview:
    """The range always ends at the server's today (KST); only start_date comes
    from the client, so current_streak and the Redis window follow server time."""

    async def test_raises_when_start_date_after_today(self, stat_service):
        with pytest.raises(exc.InvalidDateRange):
            await stat_service.get_overview("user-1", DATE + datetime.timedelta(days=1))

    async def test_allows_start_date_equal_to_today(self, stat_service):
        stat_service.stat_repo.fetch_all_results.return_value = {}
        stat_service.outage_repo.fetch_all.return_value = []

        await stat_service.get_overview("user-1", DATE)  # should not raise

    async def test_calendar_and_current_streak_end_at_today(self, stat_service):
        yesterday = DATE - datetime.timedelta(days=1)
        tomorrow = DATE + datetime.timedelta(days=1)
        stat_service.stat_repo.fetch_all_results.return_value = {
            yesterday: make_entry("SUCCESS"),
            DATE: make_entry("SUCCESS"),
            tomorrow: make_entry("SUCCESS"),
        }
        stat_service.outage_repo.fetch_all.return_value = []

        calendar, summary = await stat_service.get_overview("user-1", yesterday)

        assert [entry.date for entry in calendar] == [yesterday, DATE]
        assert summary.current_streak == 2


def days_ago(n: int) -> datetime.date:
    return DATE - datetime.timedelta(days=n)


def successes(start: int, stop: int):
    return {days_ago(i): make_entry("SUCCESS") for i in range(start, stop + 1)}


@pytest.mark.asyncio
class TestGetCurrentStreak:
    """Only the comparison of the break day with the recent records' start date
    is tested here; how the break day is found belongs to calculator tests.

    The start date is the repository's (3 days ago here, not the real window
    size), so the service must not assume its own window.
    """

    START = 3  # recent records cover days_ago(3) .. today

    def stub_recent(self, stat_service, recent):
        stat_service.stat_repo.fetch_recent_results.return_value = RecentResults(
            results=recent, start_date=days_ago(self.START)
        )
        stat_service.outage_repo.fetch_all.return_value = []

    @pytest.mark.parametrize(
        "broken_on, expected",
        [(START - 1, 2), (START, 3)],
        ids=["break-day-after-start", "break-day-on-start"],
    )
    async def test_break_on_or_after_start_date_is_final(
        self, stat_service, broken_on, expected
    ):
        # The break day is inside the records read, so the break is real
        self.stub_recent(stat_service, successes(0, broken_on - 1))
        stat_service.stat_repo.fetch_full_results.side_effect = ConnectionError(
            "db down"
        )

        assert await stat_service.get_current_streak("user-1") == expected

    async def test_break_before_start_date_uses_full_history(self, stat_service):
        # The break day (one day before the start date) was never read, so the
        # chain may go on in older records
        recent = successes(0, self.START)
        self.stub_recent(stat_service, recent)
        stat_service.stat_repo.fetch_full_results.return_value = {
            **successes(self.START + 1, 8),
            days_ago(9): make_entry("FAIL"),
            **recent,
        }

        assert await stat_service.get_current_streak("user-1") == 9

    async def test_db_failure_in_fallback_raises(self, stat_service):
        # A Redis-only count would understate a long streak, so fail instead
        self.stub_recent(stat_service, successes(0, self.START))
        stat_service.stat_repo.fetch_full_results.side_effect = ConnectionError(
            "db down"
        )

        with pytest.raises(ConnectionError):
            await stat_service.get_current_streak("user-1")


@pytest.mark.asyncio
class TestRecordWithIdentity:
    async def test_record_guess_swallows_stat_record_error(self, stat_service):
        stat_service.stat_repo.record_guess.side_effect = exc.StatRecordError("fail")
        await stat_service.record_guess(USER, DATE, True)  # should not raise

    async def test_record_hint_swallows_stat_record_error(self, stat_service):
        stat_service.stat_repo.record_hint.side_effect = exc.StatRecordError("fail")
        await stat_service.record_hint(USER, DATE)  # should not raise

    async def test_record_giveup_swallows_stat_record_error(self, stat_service):
        stat_service.stat_repo.record_giveup.side_effect = exc.StatRecordError("fail")
        await stat_service.record_giveup(USER, DATE)  # should not raise
