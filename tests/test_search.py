from datetime import UTC, datetime, timedelta

from sqlalchemy import delete

from app.models import NoteChunk
from app.search import (
    CHUNK_WORDS,
    OVERLAP_WORDS,
    Mode,
    SearchHit,
    bm25_scores,
    chunk_text,
    jaccard,
    keyword_search,
    make_chunks,
    merge,
    metadata_score,
    names_in,
    search_notes,
)


def test_bm25_counts_rare_words_more():
    docs = [["budget", "meeting"], ["sponsor", "meeting"], ["demo", "meeting"]]
    scores = bm25_scores(["sponsor", "meeting"], docs)
    assert scores[1] == 1.0
    assert scores[0] == scores[2] < 1.0


def test_bm25_is_zero_when_nothing_matches():
    assert bm25_scores(["golf"], [["budget"], ["demo"]]) == [0.0, 0.0]


def test_jaccard_is_shared_words_over_all_words():
    assert jaccard(["john", "budget"], ["john", "email"]) == 1 / 3


def test_names_skip_the_question_word():
    assert names_in("What is John's budget?") == {"john"}


def test_newer_notes_score_higher():
    now = datetime.now(UTC)
    new = metadata_score(set(), [], now, now)
    old = metadata_score(set(), [], now - timedelta(days=60), now)
    assert new > old


def test_short_note_is_one_chunk():
    assert chunk_text("hello there") == ["hello there"]


def test_long_note_overlaps_and_loses_nothing():
    words = [str(n) for n in range(1000)]
    chunks = [chunk.split() for chunk in chunk_text(" ".join(words))]
    assert all(len(chunk) <= CHUNK_WORDS for chunk in chunks)
    assert chunks[0][-OVERLAP_WORDS:] == chunks[1][:OVERLAP_WORDS]
    assert {word for chunk in chunks for word in chunk} == set(words)


async def test_search_ranks_the_right_note_first(session):
    hits = await search_notes(session, "What is John's budget?")
    assert "$50k" in hits[0].text


async def test_keyword_search_needs_a_shared_word(session):
    assert await search_notes(session, "unhappy", mode=Mode.KEYWORD) == []


async def test_vector_search_finds_the_same_meaning_in_other_words(session):
    hits = await search_notes(session, "unhappy", mode=Mode.VECTOR)
    assert "Frustrated" in hits[0].text


def hit(chunk_id: int) -> SearchHit:
    return SearchHit(chunk_id, 1, None, "", datetime.now(UTC), 0.0)


def test_merge_prefers_what_both_lists_found():
    merged = merge([hit(1), hit(2)], [hit(3), hit(2)])
    assert merged[0].chunk_id == 2
    assert len(merged) == 3


async def test_reranker_has_the_final_say(session, monkeypatch):
    async def prefers_spanish(query, texts):
        return [1.0 if "Spanish" in text else 0.0 for text in texts]

    monkeypatch.setattr("app.embeddings.rerank_scores", prefers_spanish)
    hits = await search_notes(session, "What is John's budget?")
    assert "Spanish" in hits[0].text


async def test_empty_database_finds_nothing(session):
    await session.execute(delete(NoteChunk))
    assert await search_notes(session, "budget") == []


async def test_search_finds_the_contact_when_the_note_has_only_a_first_name(session):
    chunks = await make_chunks("Carla asked for a demo.", "Carla Novak")
    assert chunks[0].text == "Carla Novak: Carla asked for a demo."


async def test_keyword_search_ignores_common_words(session):
    assert await keyword_search(session, "Who has their own?") == []
