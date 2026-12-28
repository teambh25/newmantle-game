import datetime
import uuid
from enum import StrEnum

from pydantic import BaseModel, Field


class CalendarStatus(StrEnum):
    SUCCESS_WITHOUT_HINT = "SUCCESS_WITHOUT_HINT"
    SUCCESS_WITH_HINT = "SUCCESS_WITH_HINT"
    FAIL = "FAIL"
    OUTAGE = "OUTAGE"


class CalendarEntry(BaseModel):
    date: datetime.date
    status: CalendarStatus


class StatSummary(BaseModel):
    total_success_days: int
    total_played_days: int
    success_rate: float  # percent (0-100)
    current_streak: int
    max_streak: int
    avg_guess_when_correct: float
    avg_hints_when_correct: float


class StatOverviewResp(BaseModel):
    calendar: list[CalendarEntry]
    summary: StatSummary


class StatStreakResp(BaseModel):
    current_streak: int


class UserType(StrEnum):
    USER = "user"
    GUEST = "guest"


class StatDailyResp(BaseModel):
    date: datetime.date
    status: str
    guess_count: int
    hint_count: int


class DistributionBar(BaseModel):
    from_: int = Field(serialization_alias="from")  # "from" is a Python keyword
    to: int | None  # None: no upper bound
    percent: int  # share of the people who solved it (0-100)


class GuessDistribution(BaseModel):
    bars: list[DistributionBar]
    my_bar_index: int


class DailyResultResp(BaseModel):
    # Never add the number of players here: it would reveal the service's size.
    solve_order: int | None
    top_percent: int | None
    success_rate: int | None  # percent (0-100)
    distribution: GuessDistribution | None


class StatLinkReq(BaseModel):
    guest_id: uuid.UUID
