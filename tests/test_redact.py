from app.redact import redact, redact_for_traces


def test_card_and_ssn_never_reach_claude():
    text = redact("Card 4111 1111 1111 1111, SSN 123-45-6789, order 1234567890123, on 2026-06-15")
    assert (
        text == "Card [card number removed], SSN [SSN removed], order 1234567890123, on 2026-06-15"
    )


def test_claude_sees_emails_but_traces_do_not():
    text = "Jane jane@example.com (313) 555-0142 or 313-555-0142"
    assert redact(text) == text
    assert redact_for_traces(text) == "Jane [email removed] [phone removed] or [phone removed]"


async def test_the_question_is_cleaned_before_claude_sees_it(client, claude):
    claude.will_plan()
    claude.will_say("ok")
    await client.post("/chat", json={"question": "My SSN is 123-45-6789"})
    assert "123-45" not in str(claude.requests)
