"""Tests use a real Postgres, a fake Claude and fake models, so they are free and repeatable."""

import json
import os
import re
import zlib

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage
from fakeredis import FakeAsyncRedis
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import cache, embeddings
from app.db import get_session
from app.main import app, get_claude, get_saver
from app.models import EMBEDDING_SIZE, Base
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

    def will_plan(self, find: str | None = None, change: str | None = None) -> None:
        self.will_say(json.dumps({"find": find, "change": change}))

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


# Words the fake models treat as having the same meaning.
SAME_MEANING = {"unhappy": "frustrated", "irritated": "frustrated"}


def meanings(text: str) -> set[str]:
    return {SAME_MEANING.get(word, word) for word in re.findall(r"[a-z0-9]+", text.lower())}


def fake_embedding(text: str) -> list[float]:
    vector = [0.0] * EMBEDDING_SIZE
    for word in meanings(text):
        vector[zlib.crc32(word.encode()) % EMBEDDING_SIZE] = 1.0
    return vector


@pytest.fixture(autouse=True)
def fake_models(monkeypatch):
    async def embed_texts(texts):
        return [fake_embedding(text) for text in texts]

    async def embed_query(query):
        return fake_embedding(query)

    async def rerank_scores(query, texts):
        return [float(len(meanings(query) & meanings(text))) for text in texts]

    monkeypatch.setattr(embeddings, "embed_texts", embed_texts)
    monkeypatch.setattr(embeddings, "embed_query", embed_query)
    monkeypatch.setattr(embeddings, "rerank_scores", rerank_scores)


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    fake = FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(cache, "redis", fake)
    return fake


@pytest.fixture
async def session(fake_models):
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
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
def saver():
    return InMemorySaver()


@pytest.fixture
async def client(session, claude, saver):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_claude] = lambda: claude
    app.dependency_overrides[get_saver] = lambda: saver
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
