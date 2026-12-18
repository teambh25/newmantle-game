import datetime

import pytest

from app.features.common.quiz_db import parse_quiz_file_date, quiz_file_name


def test_file_name_round_trips_to_date():
    date = datetime.date(2099, 1, 10)
    assert parse_quiz_file_date(quiz_file_name(date)) == date


@pytest.mark.parametrize(
    "name",
    ["2099-01-10.db.abc123.tmp", "notes.db", "2099-01-10.sqlite"],
    ids=["upload_temp_file", "not_a_date", "other_extension"],
)
def test_non_quiz_file_names_are_not_dates(name):
    assert parse_quiz_file_date(name) is None
