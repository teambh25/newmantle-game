import pytest_asyncio
import redis.asyncio as redis
from sqlalchemy import Column, Table, Uuid, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.cores.config import configs
from app.cores.database import create_db_engine
from app.models.models import Base

# Stub table for auth.users (Supabase auth) to satisfy FK constraints in tests.
# Uses Table directly instead of a model class to avoid duplicate class warnings.
if "auth.users" not in Base.metadata.tables:
    Table("users", Base.metadata, Column("id", Uuid, primary_key=True), schema="auth")


@pytest_asyncio.fixture
async def redis_client():
    client = redis.from_url(configs.test_redis_url, decode_responses=True)
    yield client
    await client.aclose()


# DB fixtures are lazy: only activated when a test requests db_session


@pytest_asyncio.fixture
async def db_engine():
    if not configs.test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is required for integration tests")
    engine = create_db_engine(
        configs.test_database_url,
        pool_size=configs.db_pool_size,
        max_overflow=configs.db_max_overflow,
    )
    async with engine.begin() as conn:
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS auth"))
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine):
    """Session bound to a transaction that is rolled back after each test.

    Uses SQLAlchemy's join_transaction_mode so that session.commit()
    inside production code releases a SAVEPOINT instead of the real
    transaction.  The outer transaction is rolled back in cleanup,
    leaving the DB untouched.
    """
    async with db_engine.connect() as conn:
        txn = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        yield session
        await session.close()
        await txn.rollback()
