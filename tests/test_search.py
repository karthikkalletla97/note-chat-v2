from datetime import UTC, datetime, timedelta

from app.search import (
    CHUNK_WORDS,
    OVERLAP_WORDS,
    bm25_scores,
    chunk_text,
    jaccard,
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


async def test_search_returns_nothing_without_shared_words(session):
    assert await search_notes(session, "zebra") == []
