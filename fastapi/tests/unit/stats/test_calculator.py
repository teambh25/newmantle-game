"""Unit tests for features/stats/calculator.py"""

import datetime

import pytest

from app.features.stats.calculator import (
    calc_current_streak,
    calc_max_streak,
    calc_result_summary,
    to_calendar_status,
)
from app.schemas.stats import CalendarStatus
from tests.unit.stats.conftest import make_entry

D = datetime.date  # Alias


class TestToCalendarStatus:
    def test_success_without_hint(self):
        assert (
            to_calendar_status("SUCCESS", 0, False)
            == CalendarStatus.SUCCESS_WITHOUT_HINT
        )

    def test_success_with_hint(self):
        assert (
            to_calendar_status("SUCCESS", 2, False) == CalendarStatus.SUCCESS_WITH_HINT
        )

    def test_fail(self):
        assert to_calendar_status("FAIL", 0, False) == CalendarStatus.FAIL

    def test_giveup_treated_as_fail(self):
        assert to_calendar_status("GIVEUP", 1, False) == CalendarStatus.FAIL

    def test_outage_overrides_success(self):
        assert to_calendar_status("SUCCESS", 0, True) == CalendarStatus.OUTAGE


class TestCalcCurrentStreak:
    def test_end_date_is_success(self):
        result_map = {
            D(2026, 3, 11): make_entry("FAIL"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 2

    def test_end_date_is_fail(self):
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("FAIL"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 2

    def test_end_date_is_giveup_resets_streak(self):
        # Giving up settles the day as failed, unlike FAIL (not solved yet),
        # so the streak ends immediately instead of counting from the day before
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("GIVEUP"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 0

    def test_end_date_giveup_on_outage_is_ignored(self):
        # Outage days are neutral for fairness, so even a give-up on end_date
        # does not reset the streak
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("GIVEUP"),
        }
        outage = {D(2026, 3, 13)}
        assert calc_current_streak(result_map, outage, D(2026, 3, 13)).count == 2

    def test_giveup_before_end_date_breaks_streak(self):
        # Only end_date may still be in progress; an earlier give-up is final
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("GIVEUP"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 2

    def test_end_date_no_record(self):
        result_map = {
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 1

    def test_skip_outage_date(self):
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 12)}
        assert calc_current_streak(result_map, outage, D(2026, 3, 13)).count == 2

    def test_outage_date_with_success_record(self):
        # 3/12: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 12)}
        assert calc_current_streak(result_map, outage, D(2026, 3, 13)).count == 2

    def test_outage_date_with_fail_record(self):
        # 3/12: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("FAIL"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 12)}
        assert calc_current_streak(result_map, outage, D(2026, 3, 13)).count == 2

    def test_outage_date_with_giveup_record(self):
        # 3/12: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("GIVEUP"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 12)}
        assert calc_current_streak(result_map, outage, D(2026, 3, 13)).count == 2

    def test_gap_breaks_streak(self):
        # 3/12 has no record and is not an outage — streak resets
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 1

    def test_only_outage_no_records(self):
        # Outage dates are skipped, but no SUCCESS records → streak=0
        outage = {D(2026, 3, 11), D(2026, 3, 12)}
        assert calc_current_streak({}, outage, D(2026, 3, 13)).count == 0

    def test_empty_result_map(self):
        assert calc_current_streak({}, set(), D(2026, 3, 13)).count == 0

    def test_all_success(self):
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert calc_current_streak(result_map, set(), D(2026, 3, 13)).count == 3


def broken_on(result_map, outage=frozenset()):
    return calc_current_streak(result_map, set(outage), D(2026, 3, 13)).broken_on


class TestCurrentStreakBrokenOn:
    """broken_on is the non-outage day that ended the chain."""

    def test_fail_day(self):
        result_map = {
            D(2026, 3, 11): make_entry("FAIL"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert broken_on(result_map) == D(2026, 3, 11)

    def test_day_without_record(self):
        result_map = {D(2026, 3, 13): make_entry("SUCCESS")}
        assert broken_on(result_map) == D(2026, 3, 12)

    def test_outage_day_is_skipped(self):
        result_map = {D(2026, 3, 13): make_entry("SUCCESS")}
        assert broken_on(result_map, {D(2026, 3, 12)}) == D(2026, 3, 11)

    def test_end_date_in_progress_is_not_the_break(self):
        # FAIL on end_date means not solved yet, so counting starts the day before
        result_map = {
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("FAIL"),
        }
        assert broken_on(result_map) == D(2026, 3, 11)

    def test_end_date_giveup_is_the_break(self):
        result_map = {
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("GIVEUP"),
        }
        assert broken_on(result_map) == D(2026, 3, 13)

    def test_end_date_giveup_on_outage_is_skipped(self):
        result_map = {
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("GIVEUP"),
        }
        assert broken_on(result_map, {D(2026, 3, 13)}) == D(2026, 3, 11)


class TestCalcMaxStreak:
    def test_no_record_no_outage_breaks_streak(self):
        # 3/11 has no record and is not outage — gap between 3/10 and 3/12 breaks streak
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        assert calc_max_streak(result_map, set()) == 1

    def test_single_streak(self):
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
            D(2026, 3, 13): make_entry("SUCCESS"),
        }
        assert calc_max_streak(result_map, set()) == 4

    def test_multiple_streaks_returns_max(self):
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("FAIL"),
            D(2026, 3, 13): make_entry("SUCCESS"),
            D(2026, 3, 14): make_entry("SUCCESS"),
            D(2026, 3, 15): make_entry("SUCCESS"),
            D(2026, 3, 16): make_entry("SUCCESS"),
        }
        assert calc_max_streak(result_map, set()) == 4

    def test_outage_does_not_break_streak(self):
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 11)}
        assert calc_max_streak(result_map, outage) == 2

    def test_outage_with_success_record_ignored(self):
        # 3/11: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 11)}
        assert calc_max_streak(result_map, outage) == 2

    def test_outage_with_fail_record_ignored(self):
        # 3/11: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("FAIL"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 11)}
        assert calc_max_streak(result_map, outage) == 2

    def test_outage_with_giveup_record_ignored(self):
        # 3/11: outage before record was left — ignored for fairness
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("GIVEUP"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        outage = {D(2026, 3, 11)}
        assert calc_max_streak(result_map, outage) == 2

    def test_only_outage_no_records(self):
        # Outage dates are skipped, but no SUCCESS records → max=0
        outage = {D(2026, 3, 10), D(2026, 3, 11)}
        assert calc_max_streak({}, outage) == 0

    def test_gap_breaks_streak(self):
        # 3/11 has no record and is not an outage — streak resets
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }
        assert calc_max_streak(result_map, set()) == 1

    def test_empty_result_map(self):
        assert calc_max_streak({}, set()) == 0

    def test_all_fail(self):
        result_map = {
            D(2026, 3, 10): make_entry("FAIL"),
            D(2026, 3, 11): make_entry("FAIL"),
            D(2026, 3, 12): make_entry("FAIL"),
        }
        assert calc_max_streak(result_map, set()) == 0


TODAY = D(2026, 3, 13)


class TestCalcResultSummary:
    """Totals and averages over the whole history.

    A played day is any non-outage day with a record, except today while it
    is still in progress (FAIL). Outage days count for nothing, matching the
    streaks and the calendar.
    """

    def test_counts_success_and_settled_failures(self):
        # FAIL on a past day was never finished, so it is a settled failure
        result_map = {
            D(2026, 3, 9): make_entry("SUCCESS"),
            D(2026, 3, 10): make_entry("FAIL"),
            D(2026, 3, 11): make_entry("GIVEUP"),
            D(2026, 3, 12): make_entry("SUCCESS"),
        }

        summary = calc_result_summary(result_map, set(), TODAY)

        assert summary.total_success_days == 2
        assert summary.total_played_days == 4

    @pytest.mark.parametrize(
        "today_status, success_days, played_days",
        [("FAIL", 1, 1), ("GIVEUP", 1, 2), ("SUCCESS", 2, 2)],
        ids=["in-progress-excluded", "giveup-is-settled", "success-is-settled"],
    )
    def test_today_counts_only_once_settled(
        self, today_status, success_days, played_days
    ):
        result_map = {
            D(2026, 3, 12): make_entry("SUCCESS"),
            TODAY: make_entry(today_status),
        }

        summary = calc_result_summary(result_map, set(), TODAY)

        assert summary.total_success_days == success_days
        assert summary.total_played_days == played_days

    @pytest.mark.parametrize("status", ["SUCCESS", "FAIL", "GIVEUP"])
    def test_outage_day_counts_for_nothing(self, status):
        result_map = {
            D(2026, 3, 11): make_entry("SUCCESS", guess_count=4, hint_count=2),
            D(2026, 3, 12): make_entry(status, guess_count=100, hint_count=10),
        }
        outage = {D(2026, 3, 12)}

        summary = calc_result_summary(result_map, outage, TODAY)

        assert summary.total_success_days == 1
        assert summary.total_played_days == 1
        assert summary.success_rate == 100.0
        assert summary.avg_guess_when_correct == 4.0
        assert summary.avg_hints_when_correct == 2.0

    def test_averages_cover_success_days_only(self):
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS", guess_count=4, hint_count=1),
            D(2026, 3, 11): make_entry("SUCCESS", guess_count=7, hint_count=0),
            D(2026, 3, 12): make_entry("GIVEUP", guess_count=50, hint_count=9),
        }

        summary = calc_result_summary(result_map, set(), TODAY)

        assert summary.avg_guess_when_correct == 5.5
        assert summary.avg_hints_when_correct == 0.5

    def test_success_rate_is_percent_rounded_to_two_places(self):
        result_map = {
            D(2026, 3, 10): make_entry("SUCCESS"),
            D(2026, 3, 11): make_entry("SUCCESS"),
            D(2026, 3, 12): make_entry("FAIL"),
        }

        summary = calc_result_summary(result_map, set(), TODAY)

        assert summary.success_rate == 66.67

    def test_no_success_days_gives_zero_rate_and_averages(self):
        # Played days exist, but averages have no success day to divide by
        result_map = {
            D(2026, 3, 11): make_entry("FAIL", guess_count=5, hint_count=1),
            D(2026, 3, 12): make_entry("GIVEUP", guess_count=8, hint_count=3),
        }

        summary = calc_result_summary(result_map, set(), TODAY)

        assert summary.total_success_days == 0
        assert summary.total_played_days == 2
        assert summary.success_rate == 0.0
        assert summary.avg_guess_when_correct == 0.0
        assert summary.avg_hints_when_correct == 0.0

    @pytest.mark.parametrize(
        "result_map, outage",
        [
            ({}, set()),
            ({D(2026, 3, 12): make_entry("SUCCESS")}, {D(2026, 3, 12)}),
            ({TODAY: make_entry("FAIL", guess_count=3)}, set()),
        ],
        ids=["no-records", "only-outage", "only-today-in-progress"],
    )
    def test_no_played_days_gives_zeros(self, result_map, outage):
        summary = calc_result_summary(result_map, outage, TODAY)

        assert summary.total_success_days == 0
        assert summary.total_played_days == 0
        assert summary.success_rate == 0.0
        assert summary.avg_guess_when_correct == 0.0
        assert summary.avg_hints_when_correct == 0.0
