"""Score the four kinds of search on 1,000 notes and 550 questions. Free, takes a few minutes.

  uv run python -m evals.search
  uv run python -m evals.search --missed          also list where the best search was wrong
  uv run python -m evals.search --without-names   leave contact names out of the search text

Two scores:
  first  how often the very first note is a right one
  top 5  how many right notes are in the first five, out of as many as there could be. A name
         question has one right note, the others have 20, so for those a full score is five of five.
"""

import argparse
import asyncio
import random
import time
from collections import defaultdict
from statistics import mean

from app.search import Mode, search_notes
from evals.data import Question, load
from evals.database import empty_database

KINDS = ("name", "meaning", "exact")


def range_of_luck(scores: list[tuple[Question, float]]) -> tuple[float, float]:
    """Where the score would land 95 times out of 100 with other questions like these.

    Draws the questions again at random, 1,000 times. Questions about the same thing are drawn
    together, because five ways to ask about billing are not five independent tests.
    """
    groups = defaultdict(list)
    for question, score in scores:
        groups[question.kind, question.about].append(score)
    pick = random.Random(7)
    draws = []
    for _ in range(1000):
        drawn = pick.choices(list(groups.values()), k=len(groups))
        draws.append(mean(score for group in drawn for score in group))
    draws.sort()
    return draws[25], draws[974]


async def main(show_missed: bool, add_names: bool) -> None:
    async with empty_database() as new_session, new_session() as session:
        print("Loading 500 contacts and 1,000 notes...", flush=True)
        questions = (await load(session, add_names)).questions
        await search_notes(session, "warm up")  # loads the models, so timing is fair
        print(f"\n{'':<10}" + "".join(f"{kind:^14}" for kind in (*KINDS, "all")))
        print(f"{'':<10}" + f"{'first  top 5':^14}" * 4 + "  first, 95% range")
        for mode in Mode:
            first, top5, missed = [], [], []
            started = time.perf_counter()
            for question in questions:
                hits = await search_notes(session, question.text, limit=5, mode=mode)
                right = [hit.note_id in question.right_notes for hit in hits]
                first.append((question, float(right[:1] == [True])))
                top5.append((question, sum(right) / min(5, len(question.right_notes))))
                if right[:1] != [True]:
                    missed.append((question, hits[0].text if hits else "nothing found"))
            ms = (time.perf_counter() - started) * 1000 / len(questions)

            cells = [f"{share(first, k):>5.0%}  {share(top5, k):>5.0%}" for k in (*KINDS, "all")]
            low, high = range_of_luck(first)
            print(
                f"{mode:<10}"
                + "".join(f"{cell:^14}" for cell in cells)
                + f"  {low:.0%} to {high:.0%}   {ms:.0f} ms each",
                flush=True,
            )
        if show_missed:
            print(f"\nWrong first note with {mode}:")
            for question, got in missed:
                print(f"  {question.text}\n      got: {got}")


def share(scores: list[tuple[Question, float]], kind: str) -> float:
    return mean(score for question, score in scores if kind in ("all", question.kind))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--missed", action="store_true")
    parser.add_argument("--without-names", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.missed, not args.without_names))
