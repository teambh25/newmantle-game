import datetime

from pydantic import BaseModel


class OutageDateListResp(BaseModel):
    outage_dates: list[datetime.date]


class FlushRequest(BaseModel):
    date: datetime.date


class FlushResponse(BaseModel):
    date: datetime.date
    flushed_count: int
    skipped_count: int
