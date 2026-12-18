"""Integration tests for QuizFileRepo against real SQLite files."""

import datetime
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import app.exceptions as exc
from app.features.admin.quiz_file_repo import QuizFileContent, QuizFileRepo
from app.features.common.quiz_db import QuizRow, quiz_file_name

DATE = datetime.date(2099, 1, 10)


# The .db contract the builder follows; kept here so tests use real files.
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


def _write_quiz_file(
    quiz_dir: Path,
    date: datetime.date,
    *,
    with_rows: bool = True,
    quiz_date: datetime.date | None = None,
):
    with closing(sqlite3.connect(quiz_dir / quiz_file_name(date))) as conn:
        conn.executescript(QUIZ_FILE_DDL)
        if with_rows:
            conn.execute(
                "INSERT INTO quiz VALUES (?, ?, ?, ?)",
                ((quiz_date or date).isoformat(), "정답", "랜덤", "설명"),
            )
            conn.executemany(
                "INSERT INTO scores VALUES (?, ?, ?)",
                [("사과", 90.0, 1), ("배", 80.0, 2), ("감", 10.0, None)],
            )
        conn.commit()


@pytest.fixture
def repo(tmp_path):
    return QuizFileRepo(tmp_path)


def test_list_dates_returns_only_dated_quiz_files(repo, tmp_path):
    next_day = DATE + datetime.timedelta(days=1)
    _write_quiz_file(tmp_path, DATE)
    _write_quiz_file(tmp_path, next_day)
    # Leftover temp file from an interrupted SFTP upload.
    (tmp_path / f"{quiz_file_name(DATE)}.abc123.tmp").write_bytes(b"partial")

    assert sorted(repo.list_dates()) == [DATE, next_day]


@pytest.mark.asyncio
async def test_read_quiz_returns_quiz_row_and_rank_one(repo, tmp_path):
    _write_quiz_file(tmp_path, DATE)

    assert await repo.read_quiz(DATE) == QuizFileContent(
        quiz=QuizRow(answer="정답", tag="랜덤", description="설명"),
        rank_one=("사과", 90.0),
    )


@pytest.mark.asyncio
async def test_read_quiz_returns_none_for_missing_rows(repo, tmp_path):
    _write_quiz_file(tmp_path, DATE, with_rows=False)

    assert await repo.read_quiz(DATE) == QuizFileContent(quiz=None, rank_one=None)


@pytest.mark.asyncio
async def test_read_quiz_ignores_quiz_row_of_another_date(repo, tmp_path):
    # A file built for another date but uploaded under this date's name.
    _write_quiz_file(tmp_path, DATE, quiz_date=DATE + datetime.timedelta(days=1))

    assert (await repo.read_quiz(DATE)).quiz is None


@pytest.mark.asyncio
async def test_read_quiz_raises_with_date_when_file_is_not_sqlite(repo, tmp_path):
    (tmp_path / quiz_file_name(DATE)).write_bytes(b"not sqlite" * 100)

    with pytest.raises(exc.QuizInconsistentError, match=DATE.isoformat()):
        await repo.read_quiz(DATE)
