"""Integration tests for QuizFileRepo against real SQLite files."""

import datetime

import pytest

import app.exceptions as exc
from app.features.admin.quiz_file_repo import QuizFileContent, QuizFileRepo
from app.features.common.quiz_db import QuizRow, quiz_file_name
from tests.integration.quiz_files import write_quiz_file

DATE = datetime.date(2099, 1, 10)


@pytest.fixture
def repo(tmp_path):
    return QuizFileRepo(tmp_path)


def test_list_dates_returns_only_dated_quiz_files(repo, tmp_path):
    next_day = DATE + datetime.timedelta(days=1)
    write_quiz_file(tmp_path, DATE)
    write_quiz_file(tmp_path, next_day)
    # Leftover temp file from an interrupted SFTP upload.
    (tmp_path / f"{quiz_file_name(DATE)}.abc123.tmp").write_bytes(b"partial")

    assert sorted(repo.list_dates()) == [DATE, next_day]


@pytest.mark.asyncio
async def test_read_quiz_returns_quiz_row_and_rank_one(repo, tmp_path):
    write_quiz_file(tmp_path, DATE)

    assert await repo.read_quiz(DATE) == QuizFileContent(
        quiz=QuizRow(answer="정답", tag="랜덤", description="설명"),
        rank_one=("사과", 90.0),
    )


@pytest.mark.asyncio
async def test_read_quiz_returns_none_for_missing_rows(repo, tmp_path):
    write_quiz_file(tmp_path, DATE, with_rows=False)

    assert await repo.read_quiz(DATE) == QuizFileContent(quiz=None, rank_one=None)


@pytest.mark.asyncio
async def test_read_quiz_ignores_quiz_row_of_another_date(repo, tmp_path):
    # A file built for another date but uploaded under this date's name.
    write_quiz_file(tmp_path, DATE, quiz_date=DATE + datetime.timedelta(days=1))

    assert (await repo.read_quiz(DATE)).quiz is None


@pytest.mark.asyncio
async def test_read_quiz_raises_with_date_when_file_is_not_sqlite(repo, tmp_path):
    (tmp_path / quiz_file_name(DATE)).write_bytes(b"not sqlite" * 100)

    with pytest.raises(exc.QuizInconsistentError, match=DATE.isoformat()):
        await repo.read_quiz(DATE)
