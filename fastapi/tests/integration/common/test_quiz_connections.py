"""Integration tests for QuizConnections against real quiz SQLite files."""

import datetime
import sqlite3

import pytest

from app.features.common.quiz_db import (
    QuizConnections,
    quiz_file_name,
    read_quiz_row,
)
from tests.integration.quiz_files import write_quiz_file

DATE = datetime.date(2099, 1, 10)


@pytest.fixture
def conns(tmp_path):
    conns = QuizConnections(tmp_path)
    yield conns
    conns.close()


def day(offset: int) -> datetime.date:
    return DATE + datetime.timedelta(days=offset)


def test_returns_connection_to_the_file_of_the_date(conns, tmp_path):
    write_quiz_file(tmp_path, DATE, answer="정답")

    assert read_quiz_row(conns.get(DATE), DATE).answer == "정답"


def test_file_uploaded_after_a_miss_is_opened(conns, tmp_path):
    # A miss must not be cached: a hotfix may upload today's file late.
    assert conns.get(DATE) is None
    write_quiz_file(tmp_path, DATE)

    assert conns.get(DATE) is not None


def test_open_date_keeps_reading_the_file_it_opened(conns, tmp_path):
    # Files are replaced by renaming a new file over them; an open connection
    # keeps the old file, which is why a hotfix needs a worker restart.
    write_quiz_file(tmp_path, DATE, answer="옛정답")
    assert read_quiz_row(conns.get(DATE), DATE).answer == "옛정답"

    staging = tmp_path / "staging"
    staging.mkdir()
    write_quiz_file(staging, DATE, answer="새정답").rename(
        tmp_path / quiz_file_name(DATE)
    )

    assert read_quiz_row(conns.get(DATE), DATE).answer == "옛정답"
    fresh = QuizConnections(tmp_path)
    assert read_quiz_row(fresh.get(DATE), DATE).answer == "새정답"
    fresh.close()


def test_opening_a_new_date_closes_dates_no_longer_playable(conns, tmp_path):
    for offset in (-2, -1, 0):
        write_quiz_file(tmp_path, day(offset))
    stale = conns.get(day(-2))
    kept = conns.get(day(-1))

    conns.get(day(0))

    with pytest.raises(sqlite3.ProgrammingError):
        stale.execute("SELECT 1")
    assert kept.execute("SELECT 1").fetchone() == (1,)


def test_close_closes_every_open_connection(tmp_path):
    write_quiz_file(tmp_path, DATE)
    conns = QuizConnections(tmp_path)
    conn = conns.get(DATE)

    conns.close()

    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
