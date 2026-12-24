"""A separate database for evals, emptied before each run, so your own data is never touched."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import cache
from app.config import settings
from app.models import Base

NAME = "notechat_eval"


async def search_without_cache(query: str, limit: int, search: Callable[[], Awaitable[Any]]) -> Any:
    return await search()


@asynccontextmanager
async def empty_database() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    url = make_url(settings.database_url)
    admin = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        if not await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": NAME}):
            await conn.execute(text(f"CREATE DATABASE {NAME}"))
    await admin.dispose()

    engine = create_async_engine(url.set(database=NAME))
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # The app's search cache holds results for your own notes, so don't read or write it here.
    cache.cached_search = search_without_cache
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()
