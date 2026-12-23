import pytest
from redis.asyncio import Redis

from app import cache, embeddings
from app.config import settings
from app.tools import run_tool


@pytest.fixture
def searches(monkeypatch):
    """Counts how many times a real search ran."""
    ran = []
    original = embeddings.embed_query

    async def counted(query):
        ran.append(query)
        return await original(query)

    monkeypatch.setattr(embeddings, "embed_query", counted)
    return ran


async def test_the_same_search_runs_once(session, searches):
    first = await run_tool(session, "search_notes", {"query": "budget"})
    assert await run_tool(session, "search_notes", {"query": "budget"}) == first
    assert len(searches) == 1


async def test_a_new_note_shows_up_at_once(client, session):
    await run_tool(session, "search_notes", {"query": "Zara"})
    await client.post("/notes", json={"text": "Zara prefers calls on Fridays"})
    output, _ = await run_tool(session, "search_notes", {"query": "Zara"})
    assert "Fridays" in output


async def test_a_different_limit_is_a_different_search(session, searches):
    await run_tool(session, "search_notes", {"query": "budget", "limit": 1})
    await run_tool(session, "search_notes", {"query": "budget", "limit": 2})
    assert len(searches) == 2


async def test_too_many_questions_are_refused_before_claude_is_called(client, claude, monkeypatch):
    monkeypatch.setattr(settings, "questions_per_minute", 1)
    monkeypatch.setattr(cache.time, "time", lambda: 1000.0)
    claude.will_plan()
    claude.will_say("hi")
    assert (await client.post("/chat", json={"question": "hi"})).status_code == 200
    calls = len(claude.requests)
    refused = await client.post("/chat", json={"question": "hi"})
    assert refused.status_code == 429
    assert refused.headers["retry-after"] == "60"
    assert len(claude.requests) == calls


async def test_everything_works_without_redis(client, claude, monkeypatch):
    nobody_home = Redis.from_url("redis://localhost:1", decode_responses=True)
    monkeypatch.setattr(cache, "redis", nobody_home)
    claude.will_plan(find="budget")
    claude.will_call(("search_notes", {"query": "John budget"}))
    claude.will_say("$50k")
    body = (await client.post("/chat", json={"question": "What is John's budget?"})).json()
    assert "$50k" in body["tool_calls"][0]["output"]
    assert (await client.post("/notes", json={"text": "hello"})).status_code == 201
    assert (await client.get("/health")).json() == {"status": "ok", "redis": "down"}
