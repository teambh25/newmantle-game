import dataclasses
import datetime


@dataclasses.dataclass(frozen=True)
class QuizResultEntry:
    status: str
    guess_count: int
    hint_count: int
    # Place in the order of solving that date's quiz. Only on records read one
    # date at a time; None if not solved or solved before orders were recorded.
    solve_order: int | None = None


@dataclasses.dataclass(frozen=True)
class DailyCounts:
    """Finished games of one quiz date, guests and members together."""

    guess_counts: dict[int, int]  # {guesses it took: people who solved it}
    solved: int
    giveups: int


@dataclasses.dataclass(frozen=True)
class FlushResult:
    flushed: int  # rows read from Redis and sent to DB
    written: int  # rows actually inserted or updated (unchanged rows excluded)
    skipped: int  # keys skipped due to invalid data


# {date: QuizResultEntry}
ResultMap = dict[datetime.date, QuizResultEntry]


@dataclasses.dataclass(frozen=True)
class RecentResults:
    """Records of the recent days only.

    Every date from start_date to the end date is covered, so a missing date
    in that range means "not played". Dates before start_date are unknown.
    """

    results: ResultMap
    start_date: datetime.date
