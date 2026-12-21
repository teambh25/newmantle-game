import asyncio
import datetime
import sqlite3
from pathlib import Path

import app.exceptions as exc
from app.cores.sqlite import open_readonly
from app.features.common.quiz_db import (
    QuizRow,
    parse_quiz_file_date,
    quiz_file_name,
    read_quiz_row,
)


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

    async def read_quiz(self, date: datetime.date) -> QuizRow | None:
        """Read the quiz row of the file for `date`, or None if it has none.

        Opening the file can wait on disk reads, so it runs in a worker thread
        to keep the event loop free for game requests.
        """
        return await asyncio.to_thread(_read_quiz, self.quiz_dir, date)


def _read_quiz(quiz_dir: Path, date: datetime.date) -> QuizRow | None:
    try:
        with open_readonly(quiz_dir / quiz_file_name(date)) as conn:
            return read_quiz_row(conn, date)
    except sqlite3.DatabaseError as e:
        # Not a SQLite database, or the quiz table does not match the query.
        raise exc.QuizInconsistentError(f"Quiz file {date} is unreadable: {e}") from e
