"""Naming, schema, queries and per-worker connections of the per-date quiz
SQLite files (`YYYY-MM-DD.db`).

Each file holds one quiz built outside this app:
- `scores(word PRIMARY KEY, score, rank)`: score is already rounded to two
  decimals for display. rank runs 1..max_rank and is NULL beyond it, so the file decides how many ranks are revealed. The answer word
  is not in it.
- `quiz(date PRIMARY KEY, answer, tag, description)`: the quiz of the date in
  the file name.

The admin quiz list and the game read the quiz row through the same query,
so the answer the admin list shows is the one the game serves.
"""

import datetime
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from app.cores.sqlite import QUIZ_DIR, connect_readonly
from app.utils import dates_to_close


@dataclass(frozen=True)
class QuizRow:
    answer: str
    tag: str
    description: str


def quiz_file_name(date: datetime.date) -> str:
    return f"{date.isoformat()}.db"


def parse_quiz_file_date(name: str) -> datetime.date | None:
    """Return the date of a `YYYY-MM-DD.db` file name, or None for any other
    file (e.g. a temp file left by an interrupted upload)."""
    stem, dot, ext = name.partition(".")
    if dot != "." or ext != "db":
        return None
    try:
        return datetime.date.fromisoformat(stem)
    except ValueError:
        return None


def read_quiz_row(conn: sqlite3.Connection, date: datetime.date) -> QuizRow | None:
    # Filtering by date also hides a row built for another date, so a file
    # uploaded under the wrong name reads as having no quiz.
    row = conn.execute(
        "SELECT answer, tag, description FROM quiz WHERE date = ?", (date.isoformat(),)
    ).fetchone()
    return QuizRow(*row) if row else None


def read_word_by_rank(conn: sqlite3.Connection, rank: int) -> tuple[str, float] | None:
    return conn.execute(
        "SELECT word, score FROM scores WHERE rank = ?", (rank,)
    ).fetchone()


def read_score(conn: sqlite3.Connection, word: str) -> tuple[float, int | None] | None:
    return conn.execute(
        "SELECT score, rank FROM scores WHERE word = ?", (word,)
    ).fetchone()


class QuizConnections:
    """Keeps one read-only connection per quiz date open for this worker.

    Like a connection pool, it is created once at app startup and closed at
    shutdown; repositories borrow connections from it per request. Each date
    is its own database, so it opens a date on first use and closes dates
    that can no longer be played. Files are replaced, never edited, and an
    open connection keeps reading the file it opened, so a replaced file of a
    date already open is picked up only after a worker restart.

    Connections are used only from the event loop thread, because reads are
    deliberately synchronous, so the default same-thread check stays on.
    """

    def __init__(self, quiz_dir: Path):
        self.quiz_dir = quiz_dir
        self._open: dict[datetime.date, sqlite3.Connection] = {}

    def get(self, date: datetime.date) -> sqlite3.Connection | None:
        """Return the connection for `date`, or None if it has no file.

        A miss is not remembered, so a file uploaded later is opened on the
        next call.
        """
        conn = self._open.get(date)
        if conn is not None:
            return conn
        path = self.quiz_dir / quiz_file_name(date)
        # Checked first because mode=ro reports a missing file only as a
        # generic "unable to open" error.
        if not path.is_file():
            return None
        conn = connect_readonly(path)
        # Closing releases the file, so the disk space of a deleted file is
        # returned once no worker holds it.
        for stale in dates_to_close(self._open, date):
            self._open.pop(stale).close()
        self._open[date] = conn
        return conn

    def close(self) -> None:
        for conn in self._open.values():
            conn.close()
        self._open.clear()


def create_quiz_connections() -> QuizConnections:
    return QuizConnections(QUIZ_DIR)
