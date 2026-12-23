"""Keyword search over notes.

Each chunk gets three scores between 0 and 1, blended 50/30/20:
  BM25      how well the chunk's words match, counting rare words more
  Jaccard   what share of all the words the question and the chunk have in common
  metadata  does it mention a name from the question, and how recent is it

This matches words, not meaning. "unhappy" will not find "frustrated".
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Note, NoteChunk

BM25_WEIGHT, JACCARD_WEIGHT, METADATA_WEIGHT = 0.5, 0.3, 0.2
K1, B = 1.5, 0.75  # the usual BM25 defaults
RECENCY_DAYS = 30

CHUNK_WORDS, OVERLAP_WORDS = 375, 40  # roughly 500 and 50 tokens

# Capitalised only because they start a question, so they are not names.
QUESTION_WORDS = {
    "who", "what", "when", "where", "which", "why", "how", "is", "are", "do", "does", "did",
    "can", "should", "list", "compare", "show", "find", "tell", "the", "customers", "customer",
}  # fmt: skip


@dataclass
class SearchHit:
    note_id: int
    contact_id: int | None
    text: str
    created_at: datetime
    score: float


def tokenize(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2]


def chunk_text(text: str) -> list[str]:
    words = text.split()
    step = CHUNK_WORDS - OVERLAP_WORDS
    # Stop once the previous chunk already reached the end, so the tail isn't repeated.
    starts = range(0, max(len(words) - OVERLAP_WORDS, 1), step)
    return [" ".join(words[start : start + CHUNK_WORDS]) for start in starts]


def bm25_scores(query: list[str], docs: list[list[str]]) -> list[float]:
    average_length = sum(map(len, docs)) / len(docs) or 1
    docs_containing = Counter(word for doc in docs for word in set(doc))
    scores = []
    for doc in docs:
        counts = Counter(doc)
        score = 0.0
        for word in set(query):
            n = docs_containing[word]
            rarity = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
            # A word's 10th appearance adds less than its 2nd, and long documents are marked down.
            length_penalty = K1 * (1 - B + B * len(doc) / average_length)
            score += rarity * counts[word] * (K1 + 1) / (counts[word] + length_penalty)
        scores.append(score)
    best = max(scores)
    return [score / best if best else 0.0 for score in scores]


def jaccard(query: list[str], doc: list[str]) -> float:
    a, b = set(query), set(doc)
    return len(a & b) / len(a | b) if a | b else 0.0


def names_in(query: str) -> set[str]:
    words = {word.lower() for word in re.findall(r"\b[A-Z][a-z]+", query)}
    return words - QUESTION_WORDS


def metadata_score(names: set[str], doc: list[str], created_at: datetime, now: datetime) -> float:
    name_match = 1.0 if names & set(doc) else 0.0
    age_days = max((now - created_at).total_seconds() / 86400, 0)
    return 0.7 * name_match + 0.3 * math.exp(-age_days / RECENCY_DAYS)


async def search_notes(
    session: AsyncSession, query: str, limit: int = 5, now: datetime | None = None
) -> list[SearchHit]:
    rows = (await session.execute(select(NoteChunk, Note).join(NoteChunk.note))).all()
    query_words = tokenize(query)
    if not rows or not query_words:
        return []

    now = now or datetime.now(UTC)
    docs = [tokenize(chunk.text) for chunk, _ in rows]
    names = names_in(query)

    hits = []
    for (chunk, note), doc, bm25 in zip(rows, docs, bm25_scores(query_words, docs), strict=True):
        overlap = jaccard(query_words, doc)
        if overlap == 0:
            continue  # shares no words with the question; being recent is not enough
        score = (
            BM25_WEIGHT * bm25
            + JACCARD_WEIGHT * overlap
            + METADATA_WEIGHT * metadata_score(names, doc, note.created_at, now)
        )
        hits.append(SearchHit(note.id, note.contact_id, chunk.text, note.created_at, score))

    return sorted(hits, key=lambda hit: hit.score, reverse=True)[:limit]
