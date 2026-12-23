from app.config import settings
from app.main import app, get_claude


async def test_chat_runs_the_tools_claude_asks_for(client, claude):
    contacts = (await client.get("/contacts")).json()
    john = next(c["id"] for c in contacts if c["name"] == "John Miller")
    claude.will_plan(find="John's id", change="remind to send contract")
    claude.will_call(("find_contacts", {"text": "John"}), ("search_notes", {"query": "John"}))
    claude.will_say(f"John Miller has id {john}.")
    claude.will_call(
        ("create_task", {"title": "Send contract", "contact_id": john, "due_date": "2027-01-08"})
    )
    claude.will_say("Ready for your approval.")

    waiting = (await client.post("/chat", json={"question": "Remind me to send John it"})).json()
    assert (await client.get("/tasks")).json() == []
    assert [change["description"] for change in waiting["changes"]] == [
        'Add task "Send contract" for John Miller, due 2027-01-08'
    ]

    url = f"/approvals/{waiting['approval_id']}"
    body = (await client.post(url, json={"approve": True})).json()

    assert body["answer"].startswith("Done:")
    assert body["approval_id"] is None
    called = [(call["agent"], call["name"]) for call in body["tool_calls"]]
    assert called == [
        ("retriever", "find_contacts"),
        ("retriever", "search_notes"),
        ("approval", "create_task"),
    ]
    assert (body["input_tokens"], body["output_tokens"]) == (50, 25)
    tasks = (await client.get("/tasks")).json()
    assert [(t["title"], t["contact_id"], t["due_date"]) for t in tasks] == [
        ("Send contract", john, "2027-01-08")
    ]


async def test_both_results_go_back_in_one_message_with_matching_ids(client, claude):
    claude.will_plan(find="budget")
    claude.will_call(("find_contacts", {}), ("search_notes", {"query": "budget"}))
    claude.will_say("ok")
    await client.post("/chat", json={"question": "hi"})
    question, assistant, results = claude.requests[2]["messages"]
    assert [m["role"] for m in (question, assistant, results)] == ["user", "assistant", "user"]
    assert [r["tool_use_id"] for r in results["content"]] == ["call_0", "call_1"]


async def test_claude_sees_a_tool_error_and_can_recover(client, claude):
    claude.will_plan(change="mark contact 9999 as won")
    claude.will_call(("update_contact", {"contact_id": 9999, "stage": "won"}))
    claude.will_say("I couldn't find that contact.")
    response = await client.post("/chat", json={"question": "Mark Bob as won"})
    assert response.status_code == 200
    assert claude.requests[2]["messages"][-1]["content"][0]["is_error"] is True


async def test_cut_off_reply_runs_no_tools(client, claude):
    claude.will_plan(change="add a task")
    claude.will_call(("create_task", {"title": "Half a ti"}), stop_reason="max_tokens")
    response = await client.post("/chat", json={"question": "Add a task"})
    assert response.status_code == 502
    assert (await client.get("/tasks")).json() == []


async def test_endless_tool_calls_are_stopped(client, claude):
    claude.will_plan(find="loop")
    for _ in range(settings.max_agent_turns):
        claude.will_call(("find_contacts", {}))
    response = await client.post("/chat", json={"question": "loop"})
    assert response.status_code == 502
    assert len(claude.requests) == 1 + settings.max_agent_turns


async def test_new_note_can_be_found(client, claude):
    note = await client.post("/notes", json={"text": "Zara prefers calls on Fridays"})
    assert note.status_code == 201
    claude.will_plan(find="when Zara likes calls")
    claude.will_call(("search_notes", {"query": "Zara"}))
    claude.will_say("Fridays")
    body = (await client.post("/chat", json={"question": "When does Zara like calls?"})).json()
    assert "Fridays" in body["tool_calls"][0]["output"]


async def test_bad_requests_are_rejected(client):
    assert (await client.post("/chat", json={"question": ""})).status_code == 422
    note = {"text": "hello", "contact_id": 9999}
    assert (await client.post("/notes", json=note)).status_code == 404


async def test_missing_api_key_says_so(client, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    app.dependency_overrides.pop(get_claude)
    get_claude.cache_clear()
    response = await client.post("/chat", json={"question": "hi"})
    assert response.status_code == 503
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]


async def test_the_chat_page_loads(client):
    page = await client.get("/")
    assert "Note Chat" in page.text
    for file in ("app.js", "style.css"):
        assert f"/static/{file}" in page.text
        assert (await client.get(f"/static/{file}")).status_code == 200
