import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from rejo.config import settings
from rejo.db import Base

target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def _main() -> None:
    engine = create_async_engine(settings().database_url)
    async with engine.connect() as conn:
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.commit()
        await conn.run_sync(_run)
    await engine.dispose()


asyncio.run(_main())
