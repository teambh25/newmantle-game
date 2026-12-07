"""Restore the recent window of user stats from the DB into Redis.

An operations tool for recovery, kept outside the server code. Run it inside
the fastapi container after Redis data was lost (instance loss or Redis-only
loss), before reopening the service:

    docker compose exec fastapi python -m scripts.restore_recent_stats

The server reads the recent days from Redis only and treats a missing key as
"not played", so records already flushed to the DB must be put back. Keys
already in Redis were written after the loss and are newer, so they are left
unchanged; this also makes re-running safe.

Key format, window and TTL come from the server's RedisStatKeys so that the
keys written here are exactly the ones the server reads.

The last output line compares DB records with keys found in Redis afterwards;
the two numbers must match.
"""

import asyncio
import datetime

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cores.config import configs
from app.cores.database import create_db_engine, create_session_factory
from app.features.common.redis_keys import RedisStatKeys
from app.models import UserQuizResult
from app.utils import get_today_date

# Writes the hash only when the key is absent, in one atomic step, so a record
# made by a player between the check and the write is never overwritten.
# KEYS[1] = stat key, ARGV = status, guesses, hints, TTL in seconds
# Returns 1 if written, 0 if the key already existed
SET_IF_ABSENT_SCRIPT = """
if redis.call('EXISTS', KEYS[1]) == 1 then
    return 0
end
redis.call('HSET', KEYS[1], 'status', ARGV[1], 'guesses', ARGV[2], 'hints', ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[4])
return 1
"""

CHUNK_SIZE = 1000


async def restore_recent_stats(
    session: AsyncSession, redis_client: redis.Redis, end_date: datetime.date
) -> tuple[int, int, int]:
    """Return (DB records in window, keys written, keys found in Redis after)."""
    start_date = end_date - datetime.timedelta(days=RedisStatKeys.RECENT_DAYS - 1)
    stmt = select(UserQuizResult).where(
        UserQuizResult.quiz_date >= start_date,
        UserQuizResult.quiz_date <= end_date,
    )
    rows = (await session.execute(stmt)).scalars().all()
    set_if_absent = redis_client.register_script(SET_IF_ABSENT_SCRIPT)

    written = 0
    present_after = 0
    for i in range(0, len(rows), CHUNK_SIZE):
        chunk = rows[i : i + CHUNK_SIZE]
        keys = [
            RedisStatKeys.from_user_and_date(str(r.user_id), r.quiz_date) for r in chunk
        ]

        async with redis_client.pipeline(transaction=False) as pipe:
            for k, r in zip(keys, chunk):
                await set_if_absent(
                    keys=[k.key],
                    args=[r.status.value, r.guess_count, r.hint_count, k.ttl],
                    client=pipe,
                )
            written += sum(await pipe.execute())

        # Counted again from Redis, so the output shows what is really there
        async with redis_client.pipeline(transaction=False) as pipe:
            for k in keys:
                pipe.exists(k.key)
            present_after += sum(await pipe.execute())

    return len(rows), written, present_after


async def main() -> None:
    engine = create_db_engine(configs.database_url, pool_size=1, max_overflow=0)
    redis_client = redis.from_url(configs.redis_url, decode_responses=True)
    today = get_today_date()
    try:
        async with create_session_factory(engine)() as session:
            db_rows, written, present_after = await restore_recent_stats(
                session, redis_client, today
            )
    finally:
        await redis_client.aclose()
        await engine.dispose()

    print(f"end date: {today}")
    print(f"DB records in recent window: {db_rows}")
    print(f"written: {written} / already in Redis: {db_rows - written}")
    print(f"in Redis after restore: {present_after} / {db_rows}")


if __name__ == "__main__":
    asyncio.run(main())
