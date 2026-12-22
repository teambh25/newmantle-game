import datetime
from collections.abc import Iterable
from zoneinfo import ZoneInfo

# A quiz is playable on its own date and the day after (today and yesterday,
# KST).
PLAYABLE_DAYS = 2


def extract_initial_consonant(word: str) -> str:
    CONSONANTS = [
        "ㄱ",
        "ㄲ",
        "ㄴ",
        "ㄷ",
        "ㄸ",
        "ㄹ",
        "ㅁ",
        "ㅂ",
        "ㅃ",
        "ㅅ",
        "ㅆ",
        "ㅇ",
        "ㅈ",
        "ㅉ",
        "ㅊ",
        "ㅋ",
        "ㅌ",
        "ㅍ",
        "ㅎ",
    ]
    return "".join([CONSONANTS[get_initial_consonant_index(c)] for c in word])


def get_today_date():
    return datetime.datetime.now(ZoneInfo("Asia/Seoul")).date()


def get_initial_consonant_index(ch: str):
    return (ord(ch) - ord("가")) // (
        21 * 28
    )  # 한국어 유니코드 시작은 "가", 중성과 종성의 조합의 수 = 21 * 28


def is_hangul_char(ch: str) -> bool:
    """function currently returns True only for 가~힣"""
    code = ord(ch)
    return 0xAC00 <= code <= 0xD7A3  # 가 ~ 힣


def is_hangul_string(s: str) -> bool:
    return s != "" and all(is_hangul_char(ch) for ch in s)


def is_future(date: datetime.date, today: datetime.date) -> bool:
    return date > today


def is_today(date: datetime.date, today: datetime.date):
    return date == today


def is_past(date: datetime.date, today: datetime.date):
    return date < today


def is_playable(date: datetime.date, today: datetime.date) -> bool:
    return not is_future(date, today) and (today - date).days < PLAYABLE_DAYS


def dates_to_close(
    open_dates: Iterable[datetime.date], opening: datetime.date
) -> list[datetime.date]:
    """Return the open quiz dates that can no longer be played once `opening` is.

    Only playable dates are ever opened, so `opening` is itself playable and
    anything older than the oldest date playable alongside it is stale.
    """
    oldest_kept = opening - datetime.timedelta(days=PLAYABLE_DAYS - 1)
    return [date for date in open_dates if date < oldest_kept]
