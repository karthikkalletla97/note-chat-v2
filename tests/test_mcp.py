import json

import pytest
from mcp import Client
from sqlalchemy import func, select

from app import mcp_server
from app.models import Task
from app.tools import TOOLS


@pytest.fixture
def server(session, monkeypatch):
    class SameSession:
        """Stands in for SessionLocal, so the server uses the test database."""

        async def __aenter__(self):
            return session

        async def __aexit__(self, *_):
            pass

    monkeypatch.setattr(mcp_server, "SessionLocal", SameSession)
    return mcp_server.server


async def test_mcp_offers_every_tool_and_marks_the_ones_that_write(server):
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == set(TOOLS)
    writes = {tool.name for tool in tools if not tool.annotations.read_only_hint}
    assert writes == {"update_contact", "create_task", "complete_task"}


async def test_mcp_call_changes_the_database(server, session):
    async with Client(server) as client:
        result = await client.call_tool("create_task", {"title": "Call Jane"})
    assert not result.is_error
    assert json.loads(result.content[0].text)["title"] == "Call Jane"
    assert await session.scalar(select(func.count()).select_from(Task)) == 1


async def test_mcp_reports_bad_input_as_an_error(server):
    async with Client(server) as client:
        result = await client.call_tool("complete_task", {"task_id": 9999})
    assert result.is_error
    assert "find_tasks" in result.content[0].text
