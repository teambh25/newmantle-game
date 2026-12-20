import asyncio
import datetime
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import app.exceptions as exc
from app.features.common.quiz_db import (
    QuizRow,
    open_readonly,
    parse_quiz_file_date,
    quiz_file_name,
    read_quiz_row,
    read_word_by_rank,
)


@dataclass(frozen=True)
class QuizFileContent:
    """The rows read from one quiz file; None where the row is missing."""

    quiz: QuizRow | None
    rank_one: tuple[str, float] | None


class QuizFileRepo:
    """Reads the per-date quiz files in the quiz directory.

    The quiz data is effectively sharded by date: each `YYYY-MM-DD.db` is a
    SQLite database holding one day's quiz. Listing the directory is therefore
    listing the shards, which is storage knowledge just like querying a shard,
    so both live in this repository rather than in the service or a util.
    """

    def __init__(self, quiz_dir: Path):
        self.quiz_dir = quiz_dir

    def list_dates(self) -> list[datetime.date]:
        # Listing a small local directory is fast enough to run inline.
        dates = (parse_quiz_file_date(path.name) for path in self.quiz_dir.iterdir())
        return [date for date in dates if date is not None]

    async def read_quiz(self, date: datetime.date) -> QuizFileContent:
        """Read the quiz row and the rank 1 word of the file for `date`.

        Opening the file can wait on disk reads, so it runs in a worker thread
        to keep the event loop free for game requests.
        """
        return await asyncio.to_thread(_read_quiz, self.quiz_dir, date)


def _read_quiz(quiz_dir: Path, date: datetime.date) -> QuizFileContent:
    try:
        with open_readonly(quiz_dir / quiz_file_name(date)) as conn:
            return QuizFileContent(
                quiz=read_quiz_row(conn, date), rank_one=read_word_by_rank(conn, 1)
            )
    except sqlite3.DatabaseError as e:
        # Not a SQLite database, or the schema does not match the game queries.
        raise exc.QuizInconsistentError(f"Quiz file {date} is unreadable: {e}") from e
