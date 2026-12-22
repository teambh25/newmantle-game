"""Builds quiz SQLite files that follow the builder's .db contract, so tests
read real files instead of stubbing SQLite."""

import datetime
import sqlite3
from contextlib import closing
from pathlib import Path

from app.features.common.quiz_db import quiz_file_name

QUIZ_FILE_DDL = """
CREATE TABLE scores (
    word  TEXT PRIMARY KEY CHECK (word NOT GLOB '*[^가-힣]*'),
    score REAL NOT NULL,
    rank  INTEGER
) WITHOUT ROWID;
CREATE TABLE quiz (
    date        TEXT PRIMARY KEY,
    answer      TEXT NOT NULL CHECK (answer NOT GLOB '*[^가-힣]*'),
    tag         TEXT NOT NULL,
    description TEXT NOT NULL
);
CREATE UNIQUE INDEX scores_rank ON scores(rank) WHERE rank IS NOT NULL;
PRAGMA user_version = 1;
"""

# rank runs 1..max_rank and is NULL beyond it; "감" is past max_rank.
DEFAULT_SCORES = [("사과", 90.0, 1), ("배", 80.0, 2), ("감", 10.0, None)]


def write_quiz_file(
    quiz_dir: Path,
    date: datetime.date,
    *,
    answer: str = "정답",
    tag: str = "랜덤",
    description: str = "설명",
    scores: list[tuple[str, float, int | None]] = DEFAULT_SCORES,
    with_rows: bool = True,
    quiz_date: datetime.date | None = None,
) -> Path:
    path = quiz_dir / quiz_file_name(date)
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(QUIZ_FILE_DDL)
        if with_rows:
            conn.execute(
                "INSERT INTO quiz VALUES (?, ?, ?, ?)",
                ((quiz_date or date).isoformat(), answer, tag, description),
            )
            conn.executemany("INSERT INTO scores VALUES (?, ?, ?)", scores)
        conn.commit()
    return path
