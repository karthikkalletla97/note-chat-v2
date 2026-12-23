from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Base

engine = create_async_engine(settings.database_url)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one database session per request."""
    async with SessionLocal() as session:
        yield session


@asynccontextmanager
async def open_saver(database_url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """Where LangGraph stores questions that are waiting for approval. Uses its own driver."""
    url = database_url.replace("+asyncpg", "")
    async with AsyncConnectionPool(
        url, max_size=5, open=False, kwargs={"autocommit": True, "row_factory": dict_row}
    ) as pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()  # creates its tables if they are missing
        yield saver
