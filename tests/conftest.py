"""Tests use a real Postgres and a fake Claude, so they are free and repeatable."""

import os

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db import get_session
from app.main import app, get_claude
from app.models import Base
from app.seed import seed

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/notechat_test"
)


class FakeClaude:
    """Returns scripted replies in order and remembers what it was sent."""

    def __init__(self) -> None:
        self.replies: list[Message] = []
        self.requests: list[dict] = []
        self.messages = self  # so that claude.messages.create(...) works

    async def create(self, **request) -> Message:
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.replies.pop(0)

    def will_say(self, text: str, stop_reason: str = "end_turn") -> None:
        self._add([TextBlock(type="text", text=text)], stop_reason)

    def will_call(self, *calls: tuple[str, dict], stop_reason: str = "tool_use") -> None:
        blocks = [
            ToolUseBlock(type="tool_use", id=f"call_{i}", name=name, input=args)
            for i, (name, args) in enumerate(calls)
        ]
        self._add(blocks, stop_reason)

    def _add(self, content: list, stop_reason: str) -> None:
        self.replies.append(
            Message(
                id="msg",
                type="message",
                role="assistant",
                model="fake",
                content=content,
                stop_reason=stop_reason,
                usage=Usage(input_tokens=10, output_tokens=5),
            )
        )


@pytest.fixture
async def session():
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        await seed(session)
        yield session
    await engine.dispose()


@pytest.fixture
def claude():
    return FakeClaude()


@pytest.fixture
async def client(session, claude):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_claude] = lambda: claude
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
