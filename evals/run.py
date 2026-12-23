"""Score the 50 v1 questions against the sample data.

  uv run python -m evals.run            search only, compares all four modes, free
  uv run python -m evals.run --answers  full answers from Claude, needs a key and costs money

Search is scored two ways:
  in top 3      the top 3 notes include everyone the question expects (John, Jane or both)
  ranked first  for questions about one person, the very first note is theirs
Answers are scored two ways:
  any keyword   the v1 rule, easy to pass because repeating the name in the question is enough
  all keywords  stricter, every expected word must be in the answer
"""

import argparse
import asyncio
import json
import time
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from app import graph
from app.agent import AgentError
from app.db import SessionLocal
from app.main import get_claude
from app.models import Contact
from app.search import Mode, search_notes

QUERIES = json.loads((Path(__file__).parent / "queries.json").read_text())["testQueries"]
PEOPLE = {"john": "John Miller", "jane": "Jane Cooper"}


async def score_search() -> None:
    async with SessionLocal() as session:
        names = {c.id: c.name for c in await session.scalars(select(Contact))}
        await search_notes(session, "warm up")  # loads the models, so timing is fair
        for mode in Mode:
            started = time.perf_counter()
            first = one_person = 0
            missed = []
            for item in QUERIES:
                expected = {PEOPLE[word] for word in item["expectedKeywords"] if word in PEOPLE}
                hits = await search_notes(session, item["query"], limit=3, mode=mode)
                found = [names.get(hit.contact_id) for hit in hits]
                if not expected <= set(found):
                    missed.append(item)
                if len(expected) == 1:
                    one_person += 1
                    first += found[:1] == list(expected)
            ms = (time.perf_counter() - started) * 1000 / len(QUERIES)
            passed = len(QUERIES) - len(missed)
            print(
                f"{mode:<9} in top 3: {passed}/{len(QUERIES)}   "
                f"ranked first: {first}/{one_person}   {ms:.0f} ms each"
            )
            for item in missed:
                print(f"    missed {item['id']:>2}: {item['query']}")


async def score_answers() -> None:
    any_passed = all_passed = tokens_in = tokens_out = 0
    async with SessionLocal() as session:
        for item in QUERIES:
            try:
                result = await graph.ask(get_claude(), session, InMemorySaver(), item["query"])
            except AgentError as error:
                print(f"  {item['id']:>2} error: {error}")
                continue
            found = [word in result.answer.lower() for word in item["expectedKeywords"]]
            any_passed += any(found)
            all_passed += all(found)
            tokens_in += result.input_tokens
            tokens_out += result.output_tokens
            print(f"  {item['id']:>2} any={any(found)!s:5} all={all(found)!s:5} {item['query']}")
    report("Answers, any keyword (v1 rule)", any_passed)
    report("Answers, all keywords", all_passed)
    print(f"Tokens: {tokens_in} in, {tokens_out} out")


def report(label: str, passed: int) -> None:
    print(f"{label}: {passed}/{len(QUERIES)} ({passed / len(QUERIES):.0%})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", action="store_true")
    asyncio.run(score_answers() if parser.parse_args().answers else score_search())
