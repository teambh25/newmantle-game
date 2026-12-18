"""Shared access to per-date quiz SQLite files (`YYYY-MM-DD.db`).

Each file holds one quiz built outside this app:
- `scores(word PRIMARY KEY, score, rank)` with a UNIQUE index on rank (1..N);
  the answer word is not in it.
- `quiz(date, word, tag, description)` with a single row.

The admin quiz list and the game read through the same queries, so a file
that the admin list can read is readable by the game.
"""

import datetime
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

# Container path of the quiz directory. docker-compose bind-mounts the host
# `quiz-data/` here read-only; the builder uploads files into it over SFTP.
QUIZ_DIR = Path("/data/quizzes")

SELECT_QUIZ_SQL = "SELECT date, word, tag, description FROM quiz"
SELECT_WORD_BY_RANK_SQL = "SELECT word, score FROM scores WHERE rank = ?"


@dataclass(frozen=True)
class QuizRow:
    date: str
    word: str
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


def read_quiz_row(conn: sqlite3.Connection) -> QuizRow | None:
    row = conn.execute(SELECT_QUIZ_SQL).fetchone()
    return QuizRow(*row) if row else None


def read_word_by_rank(conn: sqlite3.Connection, rank: int) -> tuple[str, float] | None:
    return conn.execute(SELECT_WORD_BY_RANK_SQL, (rank,)).fetchone()


def open_readonly(path: Path) -> closing[sqlite3.Connection]:
    # mode=ro also prevents creating an empty database when the path is missing.
    uri = f"{path.resolve().as_uri()}?mode=ro"
    return closing(sqlite3.connect(uri, uri=True))
