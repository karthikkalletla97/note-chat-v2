import asyncio

import pytest
from sqlalchemy import select

from app.db import open_saver
from app.graph import NothingToApprove, ask, decide
from app.models import Contact, Task
from tests.conftest import TEST_DATABASE_URL


def plan_a_task(claude) -> None:
    claude.will_plan(change="add a task to buy a headset")
    claude.will_call(("create_task", {"title": "Buy a headset"}))
    claude.will_say("Ready for your approval.")


async def titles(session) -> list[str]:
    return list(await session.scalars(select(Task.title)))


async def test_nothing_is_saved_until_approved(session, claude, saver):
    plan_a_task(claude)
    waiting = await ask(claude, session, saver, "Remind me to buy a headset")
    assert waiting.approval_id
    assert await titles(session) == []

    await decide(claude, session, saver, waiting.approval_id, True)
    assert await titles(session) == ["Buy a headset"]


async def test_saying_no_changes_nothing(session, claude, saver):
    plan_a_task(claude)
    waiting = await ask(claude, session, saver, "Remind me to buy a headset")
    result = await decide(claude, session, saver, waiting.approval_id, False)
    assert "Nothing was changed" in result.answer
    assert await titles(session) == []


async def test_two_clicks_make_one_change(session, claude, saver):
    plan_a_task(claude)
    waiting = await ask(claude, session, saver, "Remind me to buy a headset")
    clicks = [decide(claude, session, saver, waiting.approval_id, True) for _ in range(2)]
    results = await asyncio.gather(*clicks, return_exceptions=True)
    assert sorted(isinstance(result, NothingToApprove) for result in results) == [False, True]
    assert await titles(session) == ["Buy a headset"]


async def test_the_preview_shows_the_real_record(session, claude, saver):
    jane = await session.scalar(select(Contact).where(Contact.name == "Jane Cooper"))
    claude.will_plan(change=f"move contact {jane.id} to won")
    claude.will_call(("update_contact", {"contact_id": jane.id, "stage": "won"}))
    claude.will_say("I'll move John.")  # Wrong name. The preview must not repeat it.
    waiting = await ask(claude, session, saver, "Move Jane to won")
    assert waiting.changes[0]["description"] == "Change Jane Cooper: stage from discovery to won"


async def test_a_waiting_change_survives_a_restart(session, claude):
    plan_a_task(claude)
    async with open_saver(TEST_DATABASE_URL) as saver:
        waiting = await ask(claude, session, saver, "Remind me to buy a headset")
    async with open_saver(TEST_DATABASE_URL) as saver:
        await decide(claude, session, saver, waiting.approval_id, True)
        with pytest.raises(NothingToApprove):
            await decide(claude, session, saver, waiting.approval_id, True)
    assert await titles(session) == ["Buy a headset"]


async def test_an_unknown_id_is_a_409(client):
    assert (await client.post("/approvals/nope", json={"approve": True})).status_code == 409
