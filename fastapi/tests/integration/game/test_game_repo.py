"""Integration tests for GameRepo against real quiz SQLite files."""

import datetime

import pytest

import app.exceptions as exc
from app.features.common.quiz_db import QuizConnections, QuizRow, quiz_file_name
from app.features.game.repository import GameRepo
from tests.integration.quiz_files import write_quiz_file

DATE = datetime.date(2099, 1, 10)


@pytest.fixture
def repo(tmp_path):
    conns = QuizConnections(tmp_path)
    yield GameRepo(conns)
    conns.close()


def test_get_quiz_returns_quiz_row(repo, tmp_path):
    write_quiz_file(tmp_path, DATE, answer="정답", tag="랜덤", description="설명")

    assert repo.get_quiz(DATE) == QuizRow(answer="정답", tag="랜덤", description="설명")


@pytest.mark.parametrize(
    "kwargs",
    [{"with_rows": False}, {"quiz_date": DATE + datetime.timedelta(days=1)}],
    ids=["no_quiz_row", "quiz_row_of_another_date"],
)
def test_get_quiz_returns_none_without_quiz_row_for_date(repo, tmp_path, kwargs):
    write_quiz_file(tmp_path, DATE, **kwargs)

    assert repo.get_quiz(DATE) is None


def test_raises_when_file_is_missing(repo):
    with pytest.raises(exc.QuizNotFound, match=DATE.isoformat()):
        repo.get_quiz(DATE)


def test_raises_when_file_is_not_sqlite(repo, tmp_path):
    (tmp_path / quiz_file_name(DATE)).write_bytes(b"not sqlite" * 100)

    with pytest.raises(exc.QuizInconsistentError, match=DATE.isoformat()):
        repo.get_quiz(DATE)


@pytest.mark.parametrize(
    ("word", "expected"),
    [("사과", (90.0, 1)), ("감", (10.0, None)), ("없음", None)],
    ids=["ranked", "beyond_max_rank", "unknown_word"],
)
def test_get_score(repo, tmp_path, word, expected):
    write_quiz_file(tmp_path, DATE)

    assert repo.get_score(DATE, word) == expected


@pytest.mark.parametrize(
    ("rank", "expected"),
    [(2, ("배", 80.0)), (3, None), (2**63, None)],
    ids=["ranked", "beyond_max_rank", "beyond_sqlite_integer"],
)
def test_get_word_by_rank(repo, tmp_path, rank, expected):
    write_quiz_file(tmp_path, DATE)

    assert repo.get_word_by_rank(DATE, rank) == expected
