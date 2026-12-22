import datetime

import pytest


@pytest.fixture
def today():
    return datetime.date(2025, 8, 29)


@pytest.fixture
def yesterday(today):
    return today - datetime.timedelta(days=1)
