"""Helpers shared by integration tests (plain functions, not fixtures)."""

from sqlalchemy import text

from app.features.common.redis_keys import RedisDailyCountKeys, RedisStatKeys


async def cleanup_user_stat_keys(redis_client, user_ids, dates):
    """Delete Redis stat keys for given user/date combinations."""
    for u in user_ids:
        for d in dates:
            key = RedisStatKeys.from_user_and_date(u, d).key
            await redis_client.delete(key)


async def cleanup_guest_stat_keys(redis_client, guest_ids, dates):
    """Delete Redis guest stat keys for given guest/date combinations."""
    for g in guest_ids:
        for d in dates:
            key = RedisStatKeys.from_guest_and_date(g, d).key
            await redis_client.delete(key)


async def cleanup_daily_counts(redis_client, dates):
    """Delete the per-date counts of finished games."""
    for d in dates:
        await redis_client.delete(RedisDailyCountKeys.from_date(d).key)


async def seed_auth_users(db_session, user_ids):
    """Insert stub rows into auth.users to satisfy FK constraints."""
    for uid in user_ids:
        await db_session.execute(
            text("INSERT INTO auth.users (id) VALUES (:id) ON CONFLICT DO NOTHING"),
            {"id": uid},
        )
    await db_session.flush()
