from app import memory
from app.memory import MAX_TURNS, WAITING


def sent(claude, number: int) -> str:
    return claude.requests[number]["messages"][0]["content"]


async def ask(client, question: str, conversation_id: str | None = None) -> dict:
    body = {"question": question, "conversation_id": conversation_id}
    response = await client.post("/chat", json=body)
    assert response.status_code == 200
    return response.json()


async def test_a_follow_up_sees_the_earlier_question_and_answer(client, claude):
    claude.will_plan(find="Jane")
    claude.will_say("Jane Cooper is in discovery.")
    first = await ask(client, "Who is Jane?")
    assert "Earlier conversation" not in sent(claude, 0)

    claude.will_plan(find="Jane's budget")
    claude.will_say("No budget yet.")
    second = await ask(client, "What about her budget?", first["conversation_id"])
    assert second["conversation_id"] == first["conversation_id"]
    for request in (2, 3):  # the planner and the retriever
        assert "User: Who is Jane?\nAssistant: Jane Cooper is in discovery." in sent(
            claude, request
        )
        assert "User's message: What about her budget?" in sent(claude, request)


async def test_a_new_chat_knows_nothing_about_the_last_one(client, claude):
    for question in ("Who is Jane?", "hi"):
        claude.will_plan(find="x")
        claude.will_say("An answer.")
        await ask(client, question)
    assert "Jane" not in sent(claude, 2)


async def test_memory_says_what_happened_to_a_change(client, claude, session):
    claude.will_plan(change="add a task to buy a headset")
    claude.will_call(("create_task", {"title": "Buy a headset"}))
    claude.will_say("Ready for your approval.")
    waiting = await ask(client, "Remind me to buy a headset")
    chat = waiting["conversation_id"]
    assert (await memory.recall(session, chat)).endswith(WAITING)

    await client.post(f"/approvals/{waiting['approval_id']}", json={"approve": False})
    history = await memory.recall(session, chat)
    assert "Nothing was changed" in history
    assert WAITING not in history


async def test_only_the_latest_turns_are_kept_and_card_numbers_are_removed(session):
    for number in range(MAX_TURNS + 1):
        await memory.remember(session, "a", f"question {number}", "answer", None)
    history = await memory.recall(session, "a")
    assert "question 0" not in history
    assert history.index("question 1") < history.index(f"question {MAX_TURNS}")

    await memory.remember(session, "b", "Card 4242 4242 4242 4242", "ok", None)
    assert "4242" not in await memory.recall(session, "b")
