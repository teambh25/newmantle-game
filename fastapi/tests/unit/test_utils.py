import datetime

import pytest

import app.utils as utils


@pytest.mark.parametrize(
    "input_char, expected",
    [
        ("가", "ㄱ"),
        ("나", "ㄴ"),
        ("다", "ㄷ"),
        ("빠", "ㅃ"),
        ("싸", "ㅆ"),
        ("짜", "ㅉ"),
        ("각", "ㄱ"),
        ("앙", "ㅇ"),
        ("와", "ㅇ"),
        ("힝", "ㅎ"),
        ("힣", "ㅎ"),
        ("부침개", "ㅂㅊㄱ"),
        ("꼭두각시", "ㄲㄷㄱㅅ"),
    ],
)
def test_extract_first_consonant(input_char, expected):
    assert utils.extract_initial_consonant(input_char) == expected


@pytest.mark.parametrize(
    "input_char, expected",
    [
        ("가", True),
        ("힣", True),
        ("A", False),
        ("1", False),
        (" ", False),
        ("!", False),
        ("ㄱ", False),  # Consonant only
        ("ㅏ", False),  # Vowel only
    ],
)
def test_is_hangul_char(input_char, expected):
    assert utils.is_hangul_char(input_char) == expected


@pytest.mark.parametrize(
    "input_string, expected",
    [
        ("안녕", True),
        ("가나다", True),
        ("Hello", False),
        ("가A", False),
        ("가1", False),
        ("가!", False),
        ("", False),
        ("ㄱㄴ", False),
    ],
)
def test_is_hangul_string(input_string, expected):
    assert utils.is_hangul_string(input_string) == expected


EVICT_DAY = datetime.date(2099, 1, 10)


def day(offset: int) -> datetime.date:
    return EVICT_DAY + datetime.timedelta(days=offset)


@pytest.mark.parametrize(
    ("open_dates", "opening", "expected"),
    [
        ([day(-1)], day(0), []),
        ([day(-2), day(-1)], day(0), [day(-2)]),
        ([day(-6), day(-5)], day(0), [day(-6), day(-5)]),
        ([day(0)], day(-1), []),
    ],
    ids=[
        "keeps_yesterday",
        "closes_day_before_yesterday_at_midnight",
        "closes_all_after_idle_days",
        "keeps_newer_date_when_opening_yesterday",
    ],
)
def test_dates_to_close_keeps_only_dates_still_playable(open_dates, opening, expected):
    assert sorted(utils.dates_to_close(open_dates, opening)) == expected
