import os

os.environ["DATABASE_URL"] = "postgresql+asyncpg://rejo:rejo@localhost:5434/rejo_test"
os.environ["XAI_API_KEY"] = ""

import pytest_asyncio  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from rejo.db import ENTITY_DAILY_SQL, Base  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def fresh_db():
    from rejo import db, events

    events._pub = None

    db.engine.cache_clear()
    db._sessionmaker.cache_clear()
    eng = create_async_engine(os.environ["DATABASE_URL"])
    async with eng.begin() as c:
        await c.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        await c.exec_driver_sql("DROP VIEW IF EXISTS entity_daily")
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
        await c.exec_driver_sql(ENTITY_DAILY_SQL)
    await eng.dispose()
    yield
    await db.engine().dispose()
    db.engine.cache_clear()
    db._sessionmaker.cache_clear()
