import datetime
from dataclasses import dataclass
from typing import ClassVar

from app.utils import PLAYABLE_DAYS


class RedisOutageKeys:
    # Whole outage date list as one JSON string. Outage dates are edited
    # directly in the DB, so the TTL bounds how long a stale list can live
    # when nobody refreshes the cache after an edit.
    KEY: ClassVar[str] = "outage:dates"
    TTL_SECONDS: ClassVar[int] = 6 * 60 * 60


@dataclass(frozen=True)
class RedisStatKeys:
    # Days of recent records read from Redis (today included). Reads treat a
    # missing key inside this window as "not played", so keys must not expire
    # while their date is still inside it.
    RECENT_DAYS: ClassVar[int] = 7
    # Extra lifetime past the window, so a request that starts just before
    # midnight still finds the oldest day's key while it is being handled.
    TTL_MARGIN_SECONDS: ClassVar[int] = 60 * 60

    key: str
    ttl: int = 60 * 60 * 24 * RECENT_DAYS + TTL_MARGIN_SECONDS

    @classmethod
    def from_user_and_date(cls, user_id: str, date: datetime.date):
        return cls(key=f"user:{user_id}:quiz:{date}:stat")

    @classmethod
    def from_guest_and_date(cls, guest_id: str, date: datetime.date):
        return cls(key=f"guest:{guest_id}:quiz:{date}:stat")


@dataclass(frozen=True)
class RedisDailyCountKeys:
    """Counts of one quiz date's finished games, guests and members together.

    A hash with one field per guess count (field "87" = how many people solved
    it in 87 guesses), plus the totals below. It holds no player ids.
    """

    # People who solved it so far; its value right after a solve is that
    # player's place in the order of solving.
    SOLVED_FIELD: ClassVar[str] = "solved"
    GIVEUP_FIELD: ClassVar[str] = "giveup"

    key: str
    # Set once, on the first finished game, so the counts last for the days the
    # quiz can be played. The extra hour lets someone who finishes just before
    # the quiz closes still see the result.
    ttl: int = 60 * 60 * 24 * PLAYABLE_DAYS + 60 * 60

    @classmethod
    def from_date(cls, date: datetime.date):
        return cls(key=f"daily-counts:{date}")
