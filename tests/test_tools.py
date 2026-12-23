import json

from sqlalchemy import func, select

from app.models import Contact, Task
from app.tools import run_tool, tool_definitions


async def contact_id(session, name: str) -> int:
    return await session.scalar(select(Contact.id).where(Contact.name == name))


def test_definitions_have_what_the_api_needs():
    for tool in tool_definitions():
        assert set(tool) == {"name", "description", "input_schema"}
        assert tool["input_schema"]["type"] == "object"


async def test_find_contacts_matches_company(session):
    output, is_error = await run_tool(session, "find_contacts", {"text": "northwind"})
    assert not is_error
    assert [contact["name"] for contact in json.loads(output)] == [
        "John Miller"]


async def test_update_contact_changes_only_what_was_sent(session):
    jane = await contact_id(session, "Jane Cooper")
    _, is_error = await run_tool(
        session, "update_contact", {"contact_id": jane, "stage": "negotiation"}
    )
    assert not is_error
    contact = await session.get(Contact, jane, populate_existing=True)
    assert (contact.stage, contact.email) == (
        "negotiation", "jane@example.com")


async def test_bad_input_changes_nothing(session):
    jane = await contact_id(session, "Jane Cooper")
    output, is_error = await run_tool(
        session, "update_contact", {
            "contact_id": jane, "stage": "almost there"}
    )
    assert is_error and "stage" in output
    contact = await session.get(Contact, jane, populate_existing=True)
    assert contact.stage == "discovery"


async def test_task_for_unknown_contact_is_refused(session):
    output, is_error = await run_tool(
        session, "create_task", {"title": "Call back", "contact_id": 9999}
    )
    assert is_error and "find_contacts" in output
    assert await session.scalar(select(func.count()).select_from(Task)) == 0


async def test_unknown_tool_is_an_error(session):
    assert (await run_tool(session, "delete_everything", {}))[1]


async def test_complete_task_marks_it_done(session):
    output, _ = await run_tool(session, "create_task", {"title": "Call Jane"})
    task_id = json.loads(output)["id"]

    output, is_error = await run_tool(session, "complete_task", {"task_id": task_id})
    assert not is_error
    assert json.loads(output)["done"] is True

    output, _ = await run_tool(session, "find_tasks", {})
    assert json.loads(output) == []


async def test_complete_task_with_wrong_id_is_refused(session):
    output, is_error = await run_tool(session, "complete_task", {"task_id": 9999})
    assert is_error and "find_tasks" in output


async def test_database_failure_is_hidden_and_the_session_still_works(session):
    # Too big for the integer column, so Postgres itself refuses it.
    jane = await contact_id(session, "Jane Cooper")
    output, is_error = await run_tool(
        session, "update_contact", {"contact_id": jane, "budget_usd": 10**12}
    )
    assert is_error and output == "update_contact failed because of an internal error."
    assert not (await run_tool(session, "find_contacts", {}))[1]
