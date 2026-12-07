import pytest_asyncio

from app.features.stats.repository import StatRepository

# redis_client and db_session fixtures are defined in tests/integration/conftest.py


@pytest_asyncio.fixture
async def redis_repo(redis_client):
    """StatRepository with real Redis only (no DB session)."""
    return StatRepository(session=None, redis_client=redis_client)


@pytest_asyncio.fixture
async def repo(redis_client, db_session):
    """StatRepository with real Redis and real DB session."""
    return StatRepository(session=db_session, redis_client=redis_client)
