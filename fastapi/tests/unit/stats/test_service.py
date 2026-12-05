import datetime

import pytest

import app.exceptions as exc
from app.cores.auth import UserIdentity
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
