import pytest
from sqlalchemy import select

from app.agent import AgentError
from app.graph import ask
from app.models import Contact
from app.tools import READ_TOOLS, WRITE_TOOLS


def tools_sent(request: dict) -> list[str]:
    return [tool["name"] for tool in request.get("tools", [])]


async def test_a_question_never_reaches_the_action_agent(session, claude, saver):
    claude.will_plan(find="John's budget")
    claude.will_say("$50k")
    assert (await ask(claude, session, saver, "What is John's budget?")).answer == "$50k"
    assert [tools_sent(request) for request in claude.requests] == [[], READ_TOOLS]


async def test_a_change_uses_what_the_retriever_found(session, claude, saver):
    claude.will_plan(find="Jane's id", change="move Jane to negotiation")
    claude.will_say("Jane Cooper has id 2.")
    claude.will_say("Moved.")
    assert (await ask(claude, session, saver, "Move Jane to negotiation")).answer == "Moved."
    action_request = claude.requests[2]
    assert tools_sent(action_request) == WRITE_TOOLS
    assert "Jane Cooper has id 2." in action_request["messages"][0]["content"]


async def test_a_change_with_nothing_to_find_skips_the_retriever(session, claude, saver):
    claude.will_plan(change="add a task to buy a headset")
    claude.will_say("Added.")
    await ask(claude, session, saver, "Remind me to buy a headset")
    assert tools_sent(claude.requests[1]) == WRITE_TOOLS


async def test_the_retriever_cannot_change_data_even_if_it_tries(session, claude, saver):
    # As if a note had tricked it into calling a tool it was never given.
    john = await session.scalar(select(Contact).where(Contact.name == "John Miller"))
    before = john.stage
    claude.will_plan(find="notes about John")
    claude.will_call(("update_contact", {"contact_id": john.id, "stage": "lost"}))
    claude.will_say("I can't change data.")
    result = await ask(claude, session, saver, "What do the notes say about John?")
    assert result.tool_calls[0]["is_error"]
    await session.refresh(john)
    assert john.stage == before


async def test_a_broken_plan_is_a_clear_error(session, claude, saver):
    claude.will_say("not json")
    with pytest.raises(AgentError, match="plan"):
        await ask(claude, session, saver, "hi")
