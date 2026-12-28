"""Unit tests for features/stats/daily_result.py"""

import pytest

from app.features.stats.daily_result import build_daily_result
from app.features.stats.dto import DailyCounts, QuizResultEntry


def counts(guess_counts: dict[int, int], giveups: int = 0) -> DailyCounts:
    return DailyCounts(
        guess_counts=guess_counts, solved=sum(guess_counts.values()), giveups=giveups
    )


def solved_with(guess_count: int, solve_order: int | None = 1) -> QuizResultEntry:
    return QuizResultEntry(
        status="SUCCESS", guess_count=guess_count, hint_count=0, solve_order=solve_order
    )


GIVEUP = QuizResultEntry(status="GIVEUP", guess_count=10, hint_count=0)


class TestDistribution:
    def test_always_has_the_same_eight_ranges(self):
        bars = build_daily_result(solved_with(1), counts({1: 1})).distribution.bars

        assert [(b.from_, b.to) for b in bars] == [
            (1, 10),
            (11, 25),
            (26, 50),
            (51, 100),
            (101, 150),
            (151, 200),
            (201, 300),
            (301, None),
        ]
        assert [b.percent for b in bars] == [100, 0, 0, 0, 0, 0, 0, 0]

    @pytest.mark.parametrize(
        "guess_count, bar_index",
        [(1, 0), (10, 0), (11, 1), (300, 6), (301, 7), (5000, 7)],
    )
    def test_my_bar_holds_my_guess_count(self, guess_count, bar_index):
        result = build_daily_result(solved_with(guess_count), counts({guess_count: 1}))

        assert result.distribution.my_bar_index == bar_index
        assert result.distribution.bars[bar_index].percent == 100

    def test_percent_is_the_share_of_solvers(self):
        # Giveups are not part of the distribution
        result = build_daily_result(
            solved_with(5), counts({5: 1, 7: 1, 30: 2}, giveups=50)
        )

        assert [b.percent for b in result.distribution.bars][:3] == [50, 0, 50]

    def test_a_tiny_share_is_not_shown_as_empty(self):
        result = build_daily_result(solved_with(400), counts({30: 999, 400: 1}))

        assert result.distribution.bars[7].percent == 1


class TestTopPercent:
    def test_hidden_below_100_solvers(self):
        assert build_daily_result(solved_with(5), counts({5: 99})).top_percent is None
        assert build_daily_result(solved_with(5), counts({5: 100})).top_percent == 1

    def test_ties_share_the_better_place(self):
        # 20 people did better, so all 80 tied people are 21st
        result = build_daily_result(solved_with(30), counts({10: 20, 30: 80}))

        assert result.top_percent == 21

    def test_rounds_up(self):
        # 3rd of 200 is 1.5%
        result = build_daily_result(solved_with(9), counts({5: 2, 9: 1, 50: 197}))

        assert result.top_percent == 2


class TestSuccessRate:
    def test_hidden_below_100_finished(self):
        me = solved_with(5)

        assert build_daily_result(me, counts({5: 60}, giveups=39)).success_rate is None
        assert build_daily_result(me, counts({5: 60}, giveups=40)).success_rate == 60


class TestSolveOrder:
    @pytest.mark.parametrize(
        "order, expected",
        [(100, 100), (101, None), (None, None)],
        ids=["last-shown", "past-the-limit", "solved-before-orders-were-recorded"],
    )
    def test_shown_up_to_100th(self, order, expected):
        result = build_daily_result(solved_with(5, order), counts({5: 200}))

        assert result.solve_order == expected


class TestGiveup:
    def test_gets_only_the_success_rate(self):
        result = build_daily_result(GIVEUP, counts({5: 150}, giveups=50))

        assert result.success_rate == 75
        assert result.solve_order is None
        assert result.top_percent is None
        assert result.distribution is None


def test_response_uses_the_public_field_names():
    result = build_daily_result(solved_with(1), counts({1: 1}))

    bar = result.model_dump(by_alias=True)["distribution"]["bars"][0]
    assert bar == {"from": 1, "to": 10, "percent": 100}
