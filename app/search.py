"""Search over notes, in three steps.

1. Keyword search and vector search each make their own ranked list.
2. The two lists are merged. A note near the top of either list does well.
3. A reranking model reads the question with each of the best 20 and puts them in final order.

Keyword search is good at names and exact terms. Vector search is good at meaning, so "unhappy"
can find "frustrated". Each covers the other's weak spot.

The keyword score blends three numbers between 0 and 1, weighted 50/30/20:
  BM25      how well the chunk's words match, counting rare words more
  Jaccard   what share of all the words the question and the chunk have in common
  metadata  does it mention a name from the question, and how recent is it
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import embeddings
from app.models import Note, NoteChunk

BM25_WEIGHT, JACCARD_WEIGHT, METADATA_WEIGHT = 0.5, 0.3, 0.2
K1, B = 1.5, 0.75  # the usual BM25 defaults
RECENCY_DAYS = 30

CANDIDATES = 20  # how many notes the reranker reads
RRF_K = 60  # the usual value; a bigger number makes rank 1 matter less

CHUNK_WORDS, OVERLAP_WORDS = 375, 40  # roughly 500 and 50 tokens

# Capitalised only because they start a question, so they are not names.
QUESTION_WORDS = {
    "who", "what", "when", "where", "which", "why", "how", "is", "are", "do", "does", "did",
    "can", "should", "list", "compare", "show", "find", "tell", "the", "customers", "customer",
}  # fmt: skip

# Too common to say anything about a note. Without this, "Who has..." matches every note with "who".
COMMON_WORDS = QUESTION_WORDS | {
    "about", "and", "any", "been", "but", "for", "from", "had", "has", "have", "her", "him", "his",
    "into", "its", "not", "our", "out", "she", "that", "their", "them", "then", "there", "they",
    "this", "was", "were", "whose", "will", "with", "would", "you", "your",
}  # fmt: skip


class Mode(StrEnum):
    """Which steps to run. The app always uses RERANKED; the others let the eval compare."""

    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"
    RERANKED = "reranked"


@dataclass
class SearchHit:
    chunk_id: int
    note_id: int
    contact_id: int | None
    text: str
    created_at: datetime
    score: float


CHUNKS_WITH_NOTES = select(
    NoteChunk.id, Note.id, Note.contact_id, NoteChunk.text, Note.created_at
).join(NoteChunk.note)


def tokenize(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2]


def chunk_text(text: str) -> list[str]:
    words = text.split()
    step = CHUNK_WORDS - OVERLAP_WORDS
    # Stop once the previous chunk already reached the end, so the tail isn't repeated.
    starts = range(0, max(len(words) - OVERLAP_WORDS, 1), step)
    return [" ".join(words[start : start + CHUNK_WORDS]) for start in starts]


async def make_chunks(text: str, contact_name: str | None = None) -> list[NoteChunk]:
    """Split a note and embed each piece, ready to save.

    Each piece starts with the contact's full name, because notes often say only "Carla" or "she".
    Without it, a search for one Carla also finds every other Carla.
    """
    texts = chunk_text(text)
    if contact_name:
        texts = [f"{contact_name}: {piece}" for piece in texts]
    vectors = await embeddings.embed_texts(texts)
    return [NoteChunk(text=t, embedding=v) for t, v in zip(texts, vectors, strict=True)]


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


async def keyword_search(
    session: AsyncSession, query: str, now: datetime | None = None
) -> list[SearchHit]:
    rows = (await session.execute(CHUNKS_WITH_NOTES)).all()
    query_words = [word for word in tokenize(query) if word not in COMMON_WORDS]
    if not rows or not query_words:
        return []

    now = now or datetime.now(UTC)
    docs = [tokenize(row.text) for row in rows]
    names = names_in(query)

    hits = []
    for row, doc, bm25 in zip(rows, docs, bm25_scores(query_words, docs), strict=True):
        overlap = jaccard(query_words, doc)
        if overlap == 0:
            continue  # shares no words with the question; being recent is not enough
        score = (
            BM25_WEIGHT * bm25
            + JACCARD_WEIGHT * overlap
            + METADATA_WEIGHT * metadata_score(names, doc, row.created_at, now)
        )
        hits.append(SearchHit(*row, score=score))
    return sorted(hits, key=lambda hit: hit.score, reverse=True)[:CANDIDATES]


async def vector_search(session: AsyncSession, query: str) -> list[SearchHit]:
    # Cosine distance is 0 for the same meaning and grows as meanings differ. Postgres does the sort.
    distance = NoteChunk.embedding.cosine_distance(await embeddings.embed_query(query))
    rows = await session.execute(
        CHUNKS_WITH_NOTES.add_columns(1 - distance).order_by(distance).limit(CANDIDATES)
    )
    return [SearchHit(*row) for row in rows]


def merge(*rankings: list[SearchHit]) -> list[SearchHit]:
    """Reciprocal rank fusion: each list gives a chunk 1 / (60 + its rank), and the points add up.

    It uses ranks because the scores can't be compared: 0.8 from BM25 and 0.8 from cosine mean
    different things.
    """
    points: Counter[int] = Counter()
    by_id: dict[int, SearchHit] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            points[hit.chunk_id] += 1 / (RRF_K + rank)
            by_id[hit.chunk_id] = hit
    return [replace(by_id[chunk_id], score=score) for chunk_id, score in points.most_common()]


async def rerank(query: str, hits: list[SearchHit]) -> list[SearchHit]:
    if not hits:
        return []
    scores = await embeddings.rerank_scores(query, [hit.text for hit in hits])
    rescored = [replace(hit, score=score) for hit, score in zip(hits, scores, strict=True)]
    return sorted(rescored, key=lambda hit: hit.score, reverse=True)


async def search_notes(
    session: AsyncSession, query: str, limit: int = 5, mode: Mode = Mode.RERANKED
) -> list[SearchHit]:
    if mode is Mode.KEYWORD:
        hits = await keyword_search(session, query)
    elif mode is Mode.VECTOR:
        hits = await vector_search(session, query)
    else:
        hits = merge(await keyword_search(session, query), await vector_search(session, query))
        if mode is Mode.RERANKED:
            hits = await rerank(query, hits[:CANDIDATES])
    return hits[:limit]
