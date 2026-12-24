"""Fill an empty database with sample customers.  Run: uv run python -m app.seed

Add --reset to delete everything first, which is needed after the tables change.

John and Jane match the people in the v1 eval questions. The others are there so that search has
wrong answers to avoid.
"""

import argparse
import asyncio
from datetime import UTC, date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache
from app.db import SessionLocal, create_tables, engine
from app.models import Base, Contact, Note, Stage
from app.search import make_chunks

# name, company, stage, budget, [(date, note)]
CUSTOMERS = [
    (
        "John Miller",
        "Northwind Logistics",
        Stage.NEGOTIATION,
        50_000,
        [
            (
                date(2026, 6, 15),
                (
                    "Met with John on June 15 along with the VP of Operations and the CFO. Enterprise "
                    "customer. Budget of $50k is confirmed. Main pain point is their current vendor, who "
                    "misses support deadlines. Decision expected in 2 weeks."
                ),
            ),
            (
                date(2026, 6, 23),
                (
                    "John came to us through a warm introduction from a partner. He answers emails the "
                    "same day. The CFO is the executive sponsor. Next step is sending the contract."
                ),
            ),
        ],
    ),
    (
        "Jane Cooper",
        "Brightside Clinics",
        Stage.DISCOVERY,
        None,
        [
            (
                date(2026, 6, 1),
                (
                    "First call with Jane on June 1st. She is still in discovery and learning what tools "
                    "exist. No budget yet and no executive sponsorship. She is our single point of "
                    "contact."
                ),
            ),
            (
                date(2026, 6, 29),
                (
                    "Monthly check-in with Jane. Interested but slow to reply, usually a week or more. "
                    "Next step is a product demo for her team."
                ),
            ),
        ],
    ),
    (
        "Priya Shah",
        "Harbor Foods",
        Stage.LEAD,
        12_000,
        [
            (
                date(2026, 6, 20),
                (
                    "Priya wants reporting for three warehouses. Frustrated with spreadsheets. Asked for "
                    "pricing in writing."
                ),
            ),
        ],
    ),
    (
        "Marcus Lee",
        "Summit Legal",
        Stage.WON,
        30_000,
        [
            (
                date(2026, 5, 4),
                (
                    "Marcus signed the annual plan. Rollout starts with the Denver office, training "
                    "booked for the first week."
                ),
            ),
        ],
    ),
    (
        "Elena Garcia",
        "Vista Hotels",
        Stage.LOST,
        80_000,
        [
            (
                date(2026, 4, 2),
                (
                    "Elena chose a competitor because we lack a Spanish interface. Open to talking again "
                    "next year."
                ),
            ),
        ],
    ),
    (
        "Tom Becker",
        "Ironclad Tools",
        Stage.DISCOVERY,
        20_000,
        [
            (
                date(2026, 6, 25),
                (
                    "Tom asked about single sign on and data export. Security review is the main hurdle. "
                    "His team lead joins the next meeting."
                ),
            ),
        ],
    ),
]


async def seed(session: AsyncSession) -> None:
    for name, company, stage, budget, notes in CUSTOMERS:
        email = f"{name.split()[0].lower()}@example.com"
        contact = Contact(
            name=name, company=company, email=email, stage=stage.value, budget_usd=budget
        )
        session.add(contact)
        await session.flush()  # gives the contact its id
        for day, text in notes:
            session.add(
                Note(
                    contact_id=contact.id,
                    text=text,
                    created_at=datetime.combine(day, time(12), UTC),
                    chunks=await make_chunks(text, name),
                )
            )
    await session.commit()


async def main(reset: bool) -> None:
    if reset:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    await create_tables()
    async with SessionLocal() as session:
        if await session.scalar(select(func.count()).select_from(Contact)):
            print("The database already has contacts, so nothing was added.")
            return
        await seed(session)
        await cache.notes_changed()
        print(f"Added {len(CUSTOMERS)} sample customers.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    asyncio.run(main(parser.parse_args().reset))
