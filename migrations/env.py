import asyncio
from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from techscout.config import get_settings

url = get_settings().database_url.get_secret_value().replace('postgresql://', 'postgresql+asyncpg://', 1)


def run(connection):
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        await conn.run_sync(run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle":"named"})
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
