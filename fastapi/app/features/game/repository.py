import datetime
import sqlite3
from collections.abc import Callable

import app.exceptions as exc
from app.cores.sqlite import SQLITE_MAX_INTEGER
from app.features.common.quiz_db import (
    QuizConnections,
    QuizRow,
    read_quiz_row,
    read_score,
    read_word_by_rank,
)


class GameRepo:
    """Reads one date's quiz SQLite file through the worker's open connections.

    Reads are synchronous on purpose and run inline on the event loop. Each
    query is one indexed lookup on a memory-mapped local file and takes a few
    microseconds, while handing it to a thread pool (asyncio.to_thread or
    aiosqlite) costs more than the query itself and would need connections
    shared across threads. This holds while the file stays in the page cache;
    if reads start hitting the disk often, moving them to a thread pays off.
    """

    def __init__(self, conns: QuizConnections):
        self.conns = conns

    def get_quiz(self, date: datetime.date) -> QuizRow | None:
        return self._query(date, read_quiz_row, date)

    def get_score(
        self, date: datetime.date, word: str
    ) -> tuple[float, int | None] | None:
        """Return (score, rank) of `word`; rank is None beyond the revealed ranks."""
        return self._query(date, read_score, word)

    def get_word_by_rank(
        self, date: datetime.date, rank: int
    ) -> tuple[str, float] | None:
        # No row can hold a rank SQLite cannot store, and binding one would raise.
        if rank > SQLITE_MAX_INTEGER:
            return None
        return self._query(date, read_word_by_rank, rank)

    def _query(self, date: datetime.date, read: Callable, arg):
        conn = self.conns.get(date)
        if conn is None:
            raise exc.QuizNotFound(f"Quiz file {date} not found")
        try:
            return read(conn, arg)
        except sqlite3.DatabaseError as e:
            # Not a SQLite database, or the schema does not match the queries.
            raise exc.QuizInconsistentError(
                f"Quiz file {date} is unreadable: {e}"
            ) from e
