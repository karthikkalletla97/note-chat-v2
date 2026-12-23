"""Two small models that run on our own CPU, so there is no extra API key and no cost per call.

Embedding model   turns text into 384 numbers. Texts with similar meaning get similar numbers.
Reranking model   reads a question and a note together and scores how well the note answers it.
                  More accurate, but too slow to run on every note.

Both download once, about 150 MB in total, the first time they are used.
"""

import asyncio
from functools import lru_cache

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


@lru_cache
def _embedder() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL)


@lru_cache
def _reranker() -> TextCrossEncoder:
    return TextCrossEncoder(RERANK_MODEL)


# The models keep the CPU busy, so they run in a thread. Otherwise every other request would wait.


async def embed_texts(texts: list[str]) -> list[list[float]]:
    vectors = await asyncio.to_thread(lambda: list(_embedder().embed(texts)))
    return [vector.tolist() for vector in vectors]


async def embed_query(query: str) -> list[float]:
    # This model expects questions to be marked as questions, which query_embed does.
    vectors = await asyncio.to_thread(lambda: list(_embedder().query_embed(query)))
    return vectors[0].tolist()


async def rerank_scores(query: str, texts: list[str]) -> list[float]:
    return await asyncio.to_thread(lambda: list(_reranker().rerank(query, texts)))
