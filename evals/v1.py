"""Score the 50 questions from v1 against the 8 sample notes.  Run: uv run python -m evals.v1

  in top 3      the top 3 notes include everyone the question expects (John, Jane or both)
  ranked first  for questions about one person, the very first note is theirs

Free. evals/search.py is the same idea with 1,000 notes, so trust that one more.
"""

import asyncio
import json
import time
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Contact
from app.search import Mode, search_notes

QUERIES = json.loads((Path(__file__).parent / "v1_queries.json").read_text())["testQueries"]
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


if __name__ == "__main__":
    asyncio.run(score_search())
