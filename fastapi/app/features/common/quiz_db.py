"""Shared access to per-date quiz SQLite files (`YYYY-MM-DD.db`).

Each file holds one quiz built outside this app:
- `scores(word PRIMARY KEY, score, rank)`: rank runs 1..max_rank and is NULL
  beyond it, so the file decides how many ranks are revealed. The answer word
  is not in it.
- `quiz(date PRIMARY KEY, answer, tag, description)`: the quiz of the date in
  the file name.

The admin quiz list and the game read through the same queries, so a file
that the admin list can read is readable by the game.
"""

import datetime
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

# Container path of the quiz directory. docker-compose bind-mounts the host
# `sqlite/data/` here read-only; the builder uploads files into it over SFTP.
QUIZ_DIR = Path("/data/quizzes")

# Upper bound for memory-mapping a quiz file, not an allocation: SQLite maps
# only the file's size (about 10MB now) and pages are shared with the OS page
# cache, so mmap skips copying each page into SQLite's own cache. 64MB leaves
# room for the word pool to grow about 3x; any part beyond it is read normally.
MMAP_SIZE = 64 * 1024 * 1024

SELECT_QUIZ_SQL = "SELECT answer, tag, description FROM quiz WHERE date = ?"
SELECT_WORD_BY_RANK_SQL = "SELECT word, score FROM scores WHERE rank = ?"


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
    row = conn.execute(SELECT_QUIZ_SQL, (date.isoformat(),)).fetchone()
    return QuizRow(*row) if row else None


def read_word_by_rank(conn: sqlite3.Connection, rank: int) -> tuple[str, float] | None:
    return conn.execute(SELECT_WORD_BY_RANK_SQL, (rank,)).fetchone()


def open_readonly(path: Path) -> closing[sqlite3.Connection]:
    # mode=ro also prevents creating an empty database when the path is missing.
    # immutable=1 skips locking and change detection: files are never modified
    # in place, only replaced by renaming a new file over them.
    # Truncating a mapped file in place would kill the worker with SIGBUS;
    # the rename-only replacement above rules that out.
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute(f"PRAGMA mmap_size = {MMAP_SIZE}")
    return closing(conn)
