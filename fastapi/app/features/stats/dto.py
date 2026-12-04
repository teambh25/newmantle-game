import dataclasses
import datetime


@dataclasses.dataclass(frozen=True)
class QuizResultEntry:
    status: str
    guess_count: int
    hint_count: int


@dataclasses.dataclass(frozen=True)
class FlushResult:
    flushed: int  # rows read from Redis and sent to DB
    written: int  # rows actually inserted or updated (unchanged rows excluded)
    skipped: int  # keys skipped due to invalid data


# {date: QuizResultEntry}
ResultMap = dict[datetime.date, QuizResultEntry]
