import dataclasses
import datetime

from app.features.stats.dto import ResultMap
from app.models import UserQuizStatus
from app.schemas.stats import CalendarStatus


def to_calendar_status(status: str, hint_count: int, is_outage: bool) -> CalendarStatus:
    if is_outage:
        return CalendarStatus.OUTAGE
    if status == UserQuizStatus.SUCCESS.value:
        if hint_count > 0:
            return CalendarStatus.SUCCESS_WITH_HINT
        return CalendarStatus.SUCCESS_WITHOUT_HINT
    return CalendarStatus.FAIL


@dataclasses.dataclass(frozen=True)
class ResultSummary:
    total_success_days: int
    total_played_days: int
    success_rate: float  # percent (0-100)
    avg_guess_when_correct: float
    avg_hints_when_correct: float


def calc_result_summary(
    result_map: ResultMap,
    outage_dates: set[datetime.date],
    end_date: datetime.date,
) -> ResultSummary:
    """Totals and averages over all history.

    Outage days count for nothing, as in the streaks and the calendar.
    FAIL on end_date means not solved yet, so that day is not played yet;
    FAIL on an earlier day was never finished and counts as a failure.
    Averages cover success days only.
    """
    success_days = 0
    played_days = 0
    total_guess = 0
    total_hints = 0

    for d, entry in result_map.items():
        if d in outage_dates:
            continue
        if d == end_date and entry.status == UserQuizStatus.FAIL.value:
            continue
        played_days += 1
        if entry.status == UserQuizStatus.SUCCESS.value:
            success_days += 1
            total_guess += entry.guess_count
            total_hints += entry.hint_count

    def ratio(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 2) if denominator else 0.0

    return ResultSummary(
        total_success_days=success_days,
        total_played_days=played_days,
        success_rate=ratio(success_days * 100, played_days),
        avg_guess_when_correct=ratio(total_guess, success_days),
        avg_hints_when_correct=ratio(total_hints, success_days),
    )


@dataclasses.dataclass(frozen=True)
class CurrentStreak:
    count: int
    # The non-outage day that ended the chain: FAIL, GIVEUP or no record
    broken_on: datetime.date


def calc_current_streak(
    result_map: ResultMap,
    outage_dates: set[datetime.date],
    end_date: datetime.date,
) -> CurrentStreak:
    """Count consecutive SUCCESS days backwards from end_date.

    end_date may still be in progress, so FAIL (not solved yet) or no record
    on end_date counts from the day before. GIVEUP settles end_date as failed
    and resets the streak to 0. Outage days are ignored regardless of record.
    """
    end_entry = result_map.get(end_date)
    if (
        end_date not in outage_dates
        and end_entry
        and end_entry.status == UserQuizStatus.GIVEUP.value
    ):
        return CurrentStreak(count=0, broken_on=end_date)

    current = end_date
    if not end_entry or end_entry.status != UserQuizStatus.SUCCESS.value:
        current = end_date - datetime.timedelta(days=1)

    streak = 0
    while True:
        if current in outage_dates:
            current -= datetime.timedelta(days=1)
            continue
        entry = result_map.get(current)
        if entry and entry.status == UserQuizStatus.SUCCESS.value:
            streak += 1
            current -= datetime.timedelta(days=1)
        else:
            break
    return CurrentStreak(count=streak, broken_on=current)


def calc_max_streak(
    result_map: ResultMap,
    outage_dates: set[datetime.date],
) -> int:
    """Find the longest consecutive SUCCESS streak across all history."""
    max_streak = 0
    streak = 0
    prev_date: datetime.date | None = None

    for d in sorted(result_map.keys()):
        if d in outage_dates:
            continue

        if result_map[d].status == UserQuizStatus.SUCCESS.value:
            if prev_date is not None and _has_gap(prev_date, d, outage_dates):
                streak = 0
            streak += 1
            prev_date = d
        else:
            streak = 0

        if streak > max_streak:
            max_streak = streak

    return max_streak


def _has_gap(
    prev_date: datetime.date,
    curr_date: datetime.date,
    outage_dates: set[datetime.date],
) -> bool:
    """Check if there's a non-outage gap between two dates."""
    d = prev_date + datetime.timedelta(days=1)
    while d < curr_date:
        if d not in outage_dates:
            return True
        d += datetime.timedelta(days=1)
    return False
