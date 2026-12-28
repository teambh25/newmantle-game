"""How one finished game compares with everyone who finished the same date."""

from app.features.stats.dto import DailyCounts, QuizResultEntry
from app.models import UserQuizStatus
from app.schemas.stats import DailyResultResp, DistributionBar, GuessDistribution

# Fixed ranges, so the graph of one day can be compared with another. They get
# wider to the right because most people finish with few guesses.
GUESS_RANGES: tuple[tuple[int, int | None], ...] = (
    (1, 10),
    (11, 25),
    (26, 50),
    (51, 100),
    (101, 150),
    (151, 200),
    (201, 300),
    (301, None),
)

# Percentages of a handful of people mislead, so they are shown from here on.
MIN_PEOPLE_FOR_PERCENT = 100
MAX_SHOWN_SOLVE_ORDER = 100


def build_daily_result(entry: QuizResultEntry, counts: DailyCounts) -> DailyResultResp:
    """Build the result of a finished (SUCCESS or GIVEUP) game.

    Someone who gave up has no place among the solvers, so only the success
    rate is filled in.
    """
    success_rate = _success_rate(counts)
    if entry.status != UserQuizStatus.SUCCESS.value:
        return DailyResultResp(
            solve_order=None,
            top_percent=None,
            success_rate=success_rate,
            distribution=None,
        )

    order = entry.solve_order
    return DailyResultResp(
        solve_order=(
            order if order is not None and order <= MAX_SHOWN_SOLVE_ORDER else None
        ),
        top_percent=_top_percent(entry.guess_count, counts),
        success_rate=success_rate,
        distribution=GuessDistribution(
            bars=_bars(counts), my_bar_index=_range_index(entry.guess_count)
        ),
    )


def _success_rate(counts: DailyCounts) -> int | None:
    finished = counts.solved + counts.giveups
    if finished < MIN_PEOPLE_FOR_PERCENT:
        return None
    return round(counts.solved * 100 / finished)


def _top_percent(guess_count: int, counts: DailyCounts) -> int | None:
    """Place by fewest guesses; ties share the better place. Rounded up."""
    if counts.solved < MIN_PEOPLE_FOR_PERCENT:
        return None
    better = sum(
        n for guesses, n in counts.guess_counts.items() if guesses < guess_count
    )
    place = better + 1
    return -(-place * 100 // counts.solved)  # integer ceiling


def _bars(counts: DailyCounts) -> list[DistributionBar]:
    people = [0] * len(GUESS_RANGES)
    for guesses, n in counts.guess_counts.items():
        people[_range_index(guesses)] += n
    return [
        DistributionBar(from_=start, to=end, percent=_share(n, counts.solved))
        for (start, end), n in zip(GUESS_RANGES, people)
    ]


def _share(people: int, solved: int) -> int:
    """Whole percent, but at least 1 for a range that is not empty."""
    if people == 0:
        return 0
    return max(1, round(people * 100 / solved))


def _range_index(guess_count: int) -> int:
    return next(
        i
        for i, (_, end) in enumerate(GUESS_RANGES)
        if end is None or guess_count <= end
    )
