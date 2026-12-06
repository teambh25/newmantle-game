"""Integration tests for the outage date cache in OutageDateRepository.

Outage dates are edited directly in the database (not through the API), so the
repository serves them from a Redis cache, fills the cache from the DB on a miss,
and lets the admin read refresh it. Lives under stats/ to reuse the DB fixtures.
"""

import datetime

import httpx
import pytest
import pytest_asyncio
import redis.asyncio as redis
from sqlalchemy.dialects.postgresql import insert

from app.cores.auth import authenticate_admin
from app.dependencies.database import get_db_session
from app.dependencies.redis import get_redis_client
from app.features.common.redis_keys import RedisOutageKeys
from app.features.common.repository import OutageDateRepository
from app.main import app
from app.models import OutageDate

D1 = datetime.date(2026, 3, 10)
D2 = datetime.date(2026, 3, 12)
D3 = datetime.date(2026, 3, 14)

SIX_HOURS = 6 * 60 * 60


class FailingRedis:
    """Stub whose every async command fails, as when Redis is unreachable."""

    def __getattr__(self, name):
        async def fail(*args, **kwargs):
            raise redis.RedisError(f"{name} failed")

        return fail


async def add_outage_dates(db_session, *dates):
    """Write outage dates straight to the DB, as an edit in the Supabase UI would."""
    for d in dates:
        await db_session.execute(insert(OutageDate).values(date=d))
    await db_session.flush()


@pytest_asyncio.fixture(autouse=True)
async def cleanup_cache(redis_client):
    await redis_client.delete(RedisOutageKeys.KEY)
    yield
    await redis_client.delete(RedisOutageKeys.KEY)


@pytest_asyncio.fixture
async def outage_repo(db_session, redis_client):
    return OutageDateRepository(session=db_session, redis_client=redis_client)


@pytest_asyncio.fixture
async def cache_only_repo(redis_client):
    """Repository without a DB session: any DB access raises."""
    return OutageDateRepository(session=None, redis_client=redis_client)


@pytest.mark.asyncio
class TestFetchAll:
    async def test_cache_miss_returns_db_dates_in_order(self, outage_repo, db_session):
        await add_outage_dates(db_session, D3, D1, D2)

        assert await outage_repo.fetch_all() == [D1, D2, D3]

    async def test_cache_hit_is_served_without_db(
        self, outage_repo, cache_only_repo, db_session
    ):
        await add_outage_dates(db_session, D1, D2)
        await outage_repo.fetch_all()  # fills the cache

        assert await cache_only_repo.fetch_all() == [D1, D2]

    async def test_empty_list_is_cached(self, outage_repo, cache_only_repo):
        # No outage dates is the normal state, so "none" must be a cache hit too
        assert await outage_repo.fetch_all() == []

        assert await cache_only_repo.fetch_all() == []

    async def test_cache_expires_within_six_hours(
        self, outage_repo, redis_client, db_session
    ):
        await add_outage_dates(db_session, D1)
        await outage_repo.fetch_all()

        ttl = await redis_client.ttl(RedisOutageKeys.KEY)
        assert 0 < ttl <= SIX_HOURS

    async def test_db_edit_is_not_seen_until_cache_refresh(
        self, outage_repo, db_session
    ):
        await add_outage_dates(db_session, D1)
        await outage_repo.fetch_all()

        await add_outage_dates(db_session, D2)

        assert await outage_repo.fetch_all() == [D1]

    async def test_falls_back_to_db_when_redis_fails(self, db_session):
        await add_outage_dates(db_session, D1, D2)
        repo = OutageDateRepository(session=db_session, redis_client=FailingRedis())

        assert await repo.fetch_all() == [D1, D2]


@pytest.mark.asyncio
class TestRefresh:
    async def test_refresh_returns_current_db_dates(self, outage_repo, db_session):
        await add_outage_dates(db_session, D1)
        await outage_repo.fetch_all()
        await add_outage_dates(db_session, D2)

        assert await outage_repo.refresh() == [D1, D2]

    async def test_refresh_updates_cache_for_later_reads(
        self, outage_repo, cache_only_repo, db_session
    ):
        await add_outage_dates(db_session, D1)
        await outage_repo.fetch_all()
        await add_outage_dates(db_session, D2)

        await outage_repo.refresh()

        assert await cache_only_repo.fetch_all() == [D1, D2]


@pytest_asyncio.fixture
async def admin_client(db_session, redis_client):
    """HTTP client for the app, wired to the test DB session and Redis."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_redis_client] = lambda: redis_client
    app.dependency_overrides[authenticate_admin] = lambda: True
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.mark.asyncio
class TestRefreshEndpoint:
    async def test_refresh_returns_db_dates_and_reloads_cache(
        self, admin_client, outage_repo, cache_only_repo, db_session
    ):
        await add_outage_dates(db_session, D1)
        await outage_repo.fetch_all()
        await add_outage_dates(db_session, D2)

        resp = await admin_client.post("/admin/outage-dates/refresh")

        assert resp.status_code == 200
        assert resp.json() == {"outage_dates": [str(D1), str(D2)]}
        assert await cache_only_repo.fetch_all() == [D1, D2]
