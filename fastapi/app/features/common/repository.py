import datetime
import json

import redis.asyncio as redis
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.common.redis_keys import RedisOutageKeys
from app.models import OutageDate


class OutageDateRepository:
    """Outage dates, served from a Redis cache filled from the DB on a miss.

    Redis is only a cache here: if it fails, reads go to the DB directly so
    an outage of the cache never changes the result.
    """

    def __init__(self, session: AsyncSession, redis_client: redis.Redis):
        self.session = session
        self.redis = redis_client

    async def fetch_all(self) -> list[datetime.date]:
        cached = await self._read_cache()
        if cached is not None:
            return cached
        return await self.refresh()

    async def refresh(self) -> list[datetime.date]:
        """Read the DB and overwrite the cache, e.g. after a manual DB edit."""
        dates = await self._fetch_from_db()
        await self._write_cache(dates)
        return dates

    async def _fetch_from_db(self) -> list[datetime.date]:
        stmt = select(OutageDate.date).order_by(OutageDate.date)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def _read_cache(self) -> list[datetime.date] | None:
        try:
            raw = await self.redis.get(RedisOutageKeys.KEY)
        except redis.RedisError as e:
            logger.warning(f"outage cache read failed: {e}")
            return None
        if raw is None:
            return None
        return [datetime.date.fromisoformat(d) for d in json.loads(raw)]

    async def _write_cache(self, dates: list[datetime.date]) -> None:
        payload = json.dumps([d.isoformat() for d in dates])
        try:
            await self.redis.set(
                RedisOutageKeys.KEY, payload, ex=RedisOutageKeys.TTL_SECONDS
            )
        except redis.RedisError as e:
            logger.warning(f"outage cache write failed: {e}")
