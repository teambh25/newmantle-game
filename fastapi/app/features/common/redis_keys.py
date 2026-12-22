import datetime
from dataclasses import dataclass
from typing import ClassVar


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
