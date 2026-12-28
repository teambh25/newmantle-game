import datetime
import uuid

from loguru import logger

import app.exceptions as exc
from app.cores.auth import UserIdentity
from app.features.common.repository import OutageDateRepository
from app.features.stats.calculator import (
    calc_current_streak,
    calc_max_streak,
    calc_result_summary,
    to_calendar_status,
)
from app.features.stats.daily_result import build_daily_result
from app.features.stats.dto import FlushResult, QuizResultEntry, ResultMap
from app.features.stats.repository import StatRepository
from app.models import UserQuizStatus
from app.schemas.stats import (
    CalendarEntry,
    CalendarStatus,
    DailyResultResp,
    StatSummary,
    UserType,
)


class StatService:
    def __init__(
        self,
        stat_repo: StatRepository,
        outage_repo: OutageDateRepository,
        today: datetime.date,
    ):
        self.stat_repo = stat_repo
        self.outage_repo = outage_repo
        self.today = today

    # --- Recording (best-effort: infrastructure failure must not block game responses) ---

    async def record_guess(
        self, identity: UserIdentity, quiz_date: datetime.date, is_correct: bool
    ) -> None:
        try:
            await self.stat_repo.record_guess(
                identity.id, identity.is_guest, quiz_date, is_correct
            )
        except exc.StatRecordError:
            logger.exception(f"stat record_guess failed for {identity.id}")

    async def record_hint(
        self, identity: UserIdentity, quiz_date: datetime.date
    ) -> None:
        try:
            await self.stat_repo.record_hint(identity.id, identity.is_guest, quiz_date)
        except exc.StatRecordError:
            logger.exception(f"stat record_hint failed for {identity.id}")

    async def record_giveup(
        self, identity: UserIdentity, quiz_date: datetime.date
    ) -> None:
        try:
            await self.stat_repo.record_giveup(
                identity.id, identity.is_guest, quiz_date
            )
        except exc.StatRecordError:
            logger.exception(f"stat record_giveup failed for {identity.id}")

    # --- Batch ---

    async def flush_to_db(self, quiz_date: datetime.date) -> FlushResult:
        """Flush Redis stats for a given date to DB."""
        return await self.stat_repo.flush_stats(quiz_date)

    # --- Query ---

    async def get_overview(
        self, user_id: str, start_date: datetime.date
    ) -> tuple[list[CalendarEntry], StatSummary]:
        # The range always ends at the server's today (KST). Recent records live
        # only in Redis with a TTL measured on the server clock, so the recent
        # window and current_streak must follow server time, not the client's.
        end_date = self.today
        if start_date > end_date:
            raise exc.InvalidDateRange("start_date must not be after today")
        result_map = await self.stat_repo.fetch_all_results(user_id, end_date)
        outage_dates = set(await self.outage_repo.fetch_all())

        calendar = self._build_calendar(result_map, outage_dates, start_date, end_date)
        summary = self._build_summary(result_map, outage_dates, end_date)

        return calendar, summary

    async def get_current_streak(self, identity: UserIdentity) -> int:
        # Most streaks break within the recent records, which are cheap to read.
        # If the chain broke on a day before them, that day's record was never
        # read, so the break is not real and the full history decides. A failure
        # there propagates: a count from recent records alone would understate
        # a long streak and look correct.
        # Guests have no older records, so their streak ends with the recent ones.
        end_date = self.today
        recent = await self.stat_repo.fetch_recent_results(
            identity.id, identity.is_guest, end_date
        )
        outage_dates = set(await self.outage_repo.fetch_all())

        streak = calc_current_streak(recent.results, outage_dates, end_date)
        if identity.is_guest or streak.broken_on >= recent.start_date:
            return streak.count

        result_map = await self.stat_repo.fetch_full_results(identity.id, recent)
        return calc_current_streak(result_map, outage_dates, end_date).count

    async def get_daily(
        self, subject_id: uuid.UUID, user_type: UserType, quiz_date: datetime.date
    ) -> QuizResultEntry:
        stat = await self.stat_repo.fetch_stat(
            str(subject_id), is_guest=(user_type == UserType.GUEST), quiz_date=quiz_date
        )
        if stat is None:
            raise exc.StatNotFound(f"No stat found for {quiz_date}")
        return stat

    async def get_daily_result(
        self, identity: UserIdentity, quiz_date: datetime.date
    ) -> DailyResultResp:
        """Compare the player's finished game with everyone who finished that date.

        Raises StatNotFound until the player finishes, so the success rate does
        not hint at the difficulty beforehand, and once the counts expire.
        """
        stat = await self.stat_repo.fetch_stat(
            identity.id, identity.is_guest, quiz_date
        )
        if stat is None or stat.status == UserQuizStatus.FAIL.value:
            raise exc.StatNotFound(f"No finished game for {quiz_date}")
        counts = await self.stat_repo.fetch_daily_counts(quiz_date)
        if counts is None:
            raise exc.StatNotFound(f"No daily result for {quiz_date}")
        return build_daily_result(stat, counts)

    async def link_guest_stats(self, user_id: str, guest_id: uuid.UUID) -> None:
        await self.stat_repo.link_guest_stats(user_id, str(guest_id), self.today)

    # --- Private helpers ---

    @staticmethod
    def _build_calendar(
        result_map: ResultMap,
        outage_dates: set[datetime.date],
        start_date: datetime.date,
        end_date: datetime.date,
    ) -> list[CalendarEntry]:
        """Build calendar entries for the requested date range."""
        calendar: list[CalendarEntry] = []

        for d, entry in result_map.items():
            if start_date <= d <= end_date:
                cal_status = to_calendar_status(
                    entry.status, entry.hint_count, d in outage_dates
                )
                calendar.append(CalendarEntry(date=d, status=cal_status))

        # Add OUTAGE entries for dates with no result record
        for od in outage_dates:
            if start_date <= od <= end_date and od not in result_map:
                calendar.append(CalendarEntry(date=od, status=CalendarStatus.OUTAGE))

        calendar.sort(key=lambda c: c.date)
        return calendar

    @staticmethod
    def _build_summary(
        result_map: ResultMap,
        outage_dates: set[datetime.date],
        end_date: datetime.date,
    ) -> StatSummary:
        """Calculate summary stats from all results."""
        totals = calc_result_summary(result_map, outage_dates, end_date)

        return StatSummary(
            total_success_days=totals.total_success_days,
            total_played_days=totals.total_played_days,
            success_rate=totals.success_rate,
            current_streak=calc_current_streak(
                result_map, outage_dates, end_date
            ).count,
            max_streak=calc_max_streak(result_map, outage_dates),
            avg_guess_when_correct=totals.avg_guess_when_correct,
            avg_hints_when_correct=totals.avg_hints_when_correct,
        )
