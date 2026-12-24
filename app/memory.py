"""Remembers a conversation, so "what about her budget?" makes sense.

Each question and its answer is one row in Postgres. A new question gets the last few back as text.
"""

from typing import NamedTuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Turn
from app.redact import redact

# Older turns are left out. More would cost more on every question and rarely help.
MAX_TURNS = 6
MAX_ANSWER_CHARS = 2000

WAITING = "\n[Not saved yet. It is waiting for the user to press Approve or Cancel.]"


class Exchange(NamedTuple):
    question: str
    answer: str
    waiting: bool = False


def as_text(exchanges: list[Exchange]) -> str:
    return "\n\n".join(
        f"User: {e.question}\nAssistant: {e.answer[:MAX_ANSWER_CHARS]}{WAITING * e.waiting}"
        for e in exchanges
    )


async def recall(session: AsyncSession, conversation_id: str) -> str:
    newest = await session.scalars(
        select(Turn)
        .where(Turn.conversation_id == conversation_id)
        .order_by(Turn.id.desc())
        .limit(MAX_TURNS)
    )
    turns = reversed(newest.all())
    return as_text([Exchange(t.question, t.answer, t.approval_id is not None) for t in turns])


async def remember(
    session: AsyncSession,
    conversation_id: str,
    question: str,
    answer: str,
    approval_id: str | None,
) -> None:
    session.add(
        Turn(
            conversation_id=conversation_id,
            question=redact(question),
            answer=answer,
            approval_id=approval_id,
        )
    )
    await session.commit()


async def remember_decision(session: AsyncSession, approval_id: str, answer: str) -> None:
    """Replace "ready for approval" with what really happened."""
    await session.execute(
        update(Turn).where(Turn.approval_id == approval_id).values(answer=answer, approval_id=None)
    )
    await session.commit()
