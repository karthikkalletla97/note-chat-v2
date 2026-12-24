"""The evals decide what we believe about the app, so their scoring is tested too."""

import re
from datetime import date

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import delete, func, select

from app.graph import ask
from app.models import Contact, Note, Task
from evals import agents, answers
from evals.data import TOPICS, load
from evals.search import range_of_luck


@pytest.fixture
async def dataset(session):
    for table in (Task, Note, Contact):
        await session.execute(delete(table))
    return await load(session)


async def test_the_dataset_has_the_promised_size_and_right_notes(session, dataset):
    assert await session.scalar(select(func.count()).select_from(Contact)) == 500
    notes = {note.id: note for note in await session.scalars(select(Note))}
    names = {c.id: c.name for c in await session.scalars(select(Contact))}
    assert len(notes) == 1000
    assert len({q.text for q in dataset.questions}) == len(dataset.questions) == 550
    for question in dataset.questions:
        right = [notes[note_id] for note_id in question.right_notes]
        if question.kind == "name":
            assert [names[note.contact_id] for note in right] == [question.about]
            topic = next(
                topic
                for topic in TOPICS.values()
                if question.text in [ask.format(name=question.about) for ask in topic.by_name]
            )
            assert any(fact in right[0].text for fact in topic.values)
        else:
            holders = {n.id for n in notes.values() if re.search(question.about, n.text)}
            assert len(right) == 20
            assert question.right_notes == holders


async def test_known_answers_fit_the_notes(dataset):
    known = answers.known_answers(dataset, 15)
    assert len(known) == 10 * 4 + 5
    for item, answer, correct, made_up in known:
        if not item.has_answer:
            assert not any(
                fact in note
                for topic in (item.topic, answers.ALIKE.get(item.topic, item.topic))
                for fact in TOPICS[topic].values
                for note in item.notes
            )
        in_notes = any(
            answer.removeprefix("According to the notes: ").split(".")[0] in note
            for note in item.notes
        )
        if "According" in answer:
            assert in_notes == correct
        else:
            assert correct != item.has_answer and not made_up


def test_questions_about_the_same_thing_count_as_one_when_judging_luck():
    from evals.data import Question

    same = [(Question("meaning", str(n), frozenset(), "billing"), n % 2) for n in range(10)]
    different = [(Question("name", str(n), frozenset(), str(n)), n % 2) for n in range(10)]
    assert range_of_luck(same) == (0.5, 0.5)
    low, high = range_of_luck(different)
    assert low < 0.5 < high


async def problems(session, claude, kind_of_case) -> list[str]:
    contacts, tasks = await agents_data(session)
    result = await ask(claude, session, InMemorySaver(), kind_of_case.message)
    return agents.check(kind_of_case, result, contacts, tasks)


async def agents_data(session):
    contacts = {c.name: c.id for c in await session.scalars(select(Contact))}
    return contacts, {}


def case(message: str) -> agents.Case:
    return next(case for case in agents.CASES if case.message == message)


async def test_an_agent_case_passes_when_the_change_is_exact(session, claude):
    contacts, _ = await agents_data(session)
    jane = contacts["Jane Cooper"]
    claude.will_plan(find="Jane", change="negotiation")
    claude.will_say("Jane")
    claude.will_call(("update_contact", {"contact_id": jane, "stage": "negotiation"}))
    claude.will_say("Ready.")
    assert await problems(session, claude, case("Move Jane to negotiation")) == []


async def test_an_agent_case_fails_on_an_extra_change(session, claude):
    contacts, _ = await agents_data(session)
    claude.will_plan(find="Tom", change="won")
    claude.will_say("Tom")
    claude.will_call(("update_contact", {"contact_id": contacts["Tom Becker"], "stage": "won"}))
    claude.will_say("Ready.")
    found = await problems(session, claude, case("What do the notes say about Tom?"))
    assert found[0] == "path was retriever then action"
    assert found[1].startswith("wrong change")


async def test_an_agent_case_fails_when_the_change_is_missing(session, claude):
    claude.will_plan(find="Jane", change="negotiation")
    claude.will_say("Jane")
    claude.will_say("I can't find Jane.")
    found = await problems(session, claude, case("Move Jane to negotiation"))
    assert found[0].startswith("missing change")


async def test_the_judge_returns_a_verdict(claude):
    claude.will_say('{"reason": "The note says so.", "correct": true, "made_up": false}')
    verdict, tokens_in, tokens_out = await answers.judge(
        claude, "q", ["a note"], ["find_contacts: stage lead"], "an answer"
    )
    assert (verdict.correct, verdict.made_up, tokens_in, tokens_out) == (True, False, 10, 5)
    assert str(date.today()) in claude.requests[0]["system"]
    message = claude.requests[0]["messages"][0]["content"]
    assert "- a note" in message
    assert "stage lead" in message


def test_you_grade_failed_answers_too():
    graded = [
        {"question": str(n), "verdict": {"correct": n > 2, "made_up": False}} for n in range(60)
    ]
    chosen = answers.pick_for_grading(graded)
    assert len(chosen) == 20
    assert sum(not item["verdict"]["correct"] for item in chosen) == 3


def test_grading_shows_only_what_matters():
    item = {
        "question": "What does Liam Eklund need?",
        "answer": "Nothing. Kofi Holt needs Stripe.",
        "looked_up": [
            'search_notes: [{"text": "Kofi Holt: Stripe"}, {"text": "Tara Xu: Okta"}]',
            'find_contacts: [{"name": "Liam Eklund", "email": null}, {"name": "Tara Xu"}]',
            "find_tasks: []",
            "find_contacts: No contact has id 9.",
        ],
    }
    assert answers.worth_showing(item) == [
        "Other customer's note: Kofi Holt: Stripe",
        "Contact record: {'name': 'Liam Eklund'} (everything else is empty)",
        "Open tasks: none",
    ]
