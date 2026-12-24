"""Makes 500 contacts, 1,000 notes and 550 questions, with the right notes known for each question.

The notes are made from templates, picked with a fixed random seed. The data is the same on every
run, so two scores can be compared. It is made up, so scores on real notes will differ.

Three kinds of question:
  name     300  "What problem does Priya Nair want us to fix?"  one right note, many look like it
  meaning  150  "Who wastes time on manual billing?"            the notes say it in other words
  exact    100  "Who mentioned Zendesk?"                        a product name, spelled the same

About half the notes use only a first name, and about 12 contacts share each first name. Real notes
are like that too.
"""

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import combinations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Contact, Note
from app.search import make_chunks

CONTACTS = 500
NAME_QUESTIONS = 300

FIRST_NAMES = [
    "Aisha", "Ben", "Carla", "Daniel", "Emma", "Felix", "Grace", "Hassan", "Ingrid", "Jorge",
    "Keiko", "Liam", "Maya", "Nikhil", "Olivia", "Pavel", "Quinn", "Rosa", "Sanjay", "Tara", "Umar",
    "Vera", "Walter", "Ximena", "Yusuf", "Zoe", "Amir", "Bianca", "Colin", "Devi", "Erik", "Fatima",
    "Gavin", "Hana", "Ivan", "Julia", "Kofi", "Lena", "Mateo", "Nora",
]  # fmt: skip
LAST_NAMES = [
    "Abbott", "Bauer", "Castro", "Dubois", "Eklund", "Fischer", "Gupta", "Haddad", "Ibrahim",
    "Jensen", "Kowalski", "Lindgren", "Mbeki", "Novak", "Okafor", "Petrov", "Quintero", "Rossi",
    "Sato", "Tanaka", "Ueda", "Vargas", "Weber", "Xu", "Yilmaz", "Zhang", "Alvarez", "Brandt",
    "Chen", "Diaz", "Evans", "Ferrari", "Goldberg", "Hughes", "Iyer", "Johansson", "Kaur", "Larsen",
    "Moreau", "Nakamura", "Ortiz", "Patel", "Ramirez", "Singh", "Torres", "Urban", "Vogel", "Walsh",
    "Yamamoto", "Zimmer", "Adeyemi", "Bishop", "Cohen", "Doyle", "Emerson", "Flores", "Greene",
    "Holt", "Ismail", "Jacobs",
]  # fmt: skip

# What the note says -> five questions that ask for it in different words.
PROBLEMS = {
    "two clerks type every invoice by hand and they go out late": [
        "Who wastes time on manual billing?",
        "Whose accounts receivable process is not automated?",
        "Which customers send bills to their clients too slowly?",
        "Who does repetitive data entry in finance?",
        "Who would benefit from automatic invoicing?",
    ],
    "the website goes down whenever traffic peaks": [
        "Who has reliability trouble at busy times?",
        "Whose online store crashes under load?",
        "Which customers need better uptime?",
        "Who has a scaling problem?",
        "Who suffers outages when many visitors arrive?",
    ],
    "new hires need three months before they are useful": [
        "Whose onboarding of staff is too slow?",
        "Who has trouble training employees?",
        "Which customers take too long to get people up to speed?",
        "Who wants a shorter ramp up time for recruits?",
        "Who needs help with employee training?",
    ],
    "nobody can tell how many items are left in the warehouse": [
        "Who lacks visibility into inventory?",
        "Who has a stock tracking problem?",
        "Which customers don't know their stock levels?",
        "Who needs inventory management?",
        "Who can't count what they have in storage?",
    ],
    "each department keeps its own copy of the client list": [
        "Who suffers from duplicate records?",
        "Who has no single source of truth for customer data?",
        "Which customers have data silos?",
        "Whose teams don't share contact information?",
        "Who needs one central database of clients?",
    ],
    "patients keep missing their appointments": [
        "Who struggles with no shows?",
        "Which clinics lose bookings because people don't turn up?",
        "Who needs automatic visit reminders?",
        "Which healthcare customers have attendance problems?",
        "Whose doctors sit idle because of skipped visits?",
    ],
    "drivers get sent on routes that cross each other": [
        "Who has inefficient delivery planning?",
        "Which customers waste fuel on bad logistics?",
        "Who needs route optimization?",
        "Whose fleet is badly scheduled?",
        "Who has trouble coordinating trucks?",
    ],
    "the monthly numbers take a week to put together": [
        "Who finds reporting too slow?",
        "Who needs faster financial reports?",
        "Which customers spend days closing the books?",
        "Who wants a live dashboard of results?",
        "Whose analysts lose time compiling figures?",
    ],
    "people keep using weak passwords and sharing them": [
        "Who worries about poor login security?",
        "Which customers have bad credential habits?",
        "Who needs multi factor authentication?",
        "Whose staff are careless with account access?",
        "Who is at risk of a breach through stolen logins?",
    ],
    "callers wait twenty minutes before anyone picks up": [
        "Whose phone support is understaffed?",
        "Who has long hold times?",
        "Which customers have a slow call center?",
        "Who needs help answering the phone faster?",
        "Whose clients get stuck in a queue?",
    ],
}
DOUBTS = {
    "it costs twice what they pay today": [
        "Who thinks we are too expensive?",
        "Who has a pricing objection?",
        "Which customers might want a discount?",
        "Who says we are over budget?",
        "Who finds a cheaper deal with their current supplier?",
    ],
    "moving years of history over could lose something": [
        "Who is nervous about data migration?",
        "Who fears losing old records in the switch?",
        "Which customers need a safe import of their archive?",
        "Who wants a guarantee that their past data survives?",
        "Who is afraid of the transfer from the old system?",
    ],
    "the legal team wants everything stored inside Germany": [
        "Who has data residency requirements?",
        "Who needs hosting in the EU?",
        "Which customers care where the servers are?",
        "Whose lawyers restrict the location of data?",
        "Who has a GDPR style concern?",
    ],
    "the last rollout failed and the team is tired of new tools": [
        "Who has change fatigue?",
        "Whose previous software project went badly?",
        "Which customers had a poor implementation before?",
        "Whose staff will resist adopting another product?",
        "Who was burned by an earlier deployment?",
    ],
    "we are a small company and might not be around in five years": [
        "Who doubts our long term viability?",
        "Who worries that we could go out of business?",
        "Which customers see us as a risky young vendor?",
        "Who wants proof of our financial stability?",
        "Who thinks a startup is too risky?",
    ],
    "the contract locks them in for three years": [
        "Who dislikes the length of the commitment?",
        "Who wants a shorter agreement?",
        "Which customers would prefer to pay month to month?",
        "Who wants an easier way to cancel?",
        "Who objects to a multi year term?",
    ],
    "there is no version that works without internet": [
        "Who needs offline access?",
        "Who works in places with no signal?",
        "Which customers have bad connectivity?",
        "Who wants the app to run while disconnected?",
        "Whose field staff can't rely on Wi-Fi?",
    ],
    "the screens looked cluttered to the older staff": [
        "Who finds our interface hard to use?",
        "Who complained about our design?",
        "Which customers want a simpler layout?",
        "Who has a usability concern?",
        "Whose employees were confused by the UI?",
    ],
    "a cousin of the owner could build it for less": [
        "Who may develop their own in house?",
        "Who has a relative offering to make the software?",
        "Which customers are weighing build versus buy?",
        "Where are we competing with a family member?",
        "Who might get a custom made alternative?",
    ],
    "our answers to the security questionnaire were incomplete": [
        "Whose compliance review is stuck?",
        "Who is waiting for more details about how we protect data?",
        "Which customers have an unfinished vendor risk assessment?",
        "Who needs us to fill in missing audit information?",
        "Whose infosec team is not satisfied?",
    ],
}
PERSONAL = {
    "just had a baby and works mornings only": [
        "Who recently became a parent?",
        "Who has a newborn at home?",
        "Who should I congratulate on a new child?",
        "Who can't meet in the afternoon?",
        "Who is on a reduced schedule because of family?",
    ],
    "is training for a marathon in the spring": [
        "Who is a keen runner?",
        "Who is preparing for a race?",
        "Who enjoys long distance running?",
        "Who is into fitness?",
        "Who would like running shoes as a gift?",
    ],
    "is moving to Lisbon in the autumn": [
        "Who is relocating abroad?",
        "Who will live in Portugal?",
        "Who is about to change country?",
        "Whose home address will change this fall?",
        "Who is emigrating?",
    ],
    "is out for two weeks after knee surgery": [
        "Who is on medical leave?",
        "Who had an operation?",
        "Who is recovering from a leg injury?",
        "Who should get a get well soon card?",
        "Who is away for health reasons?",
    ],
    "coaches a youth football team on weekends": [
        "Who volunteers with kids' sports?",
        "Who trains young players?",
        "Who is busy on Saturdays with children's soccer?",
        "Who is a sports coach?",
        "Who helps out at a junior club?",
    ],
    "is allergic to nuts, so careful with gift baskets": [
        "Who has a food restriction?",
        "Who should not get almond cookies?",
        "Who could get sick from peanuts?",
        "Whose diet matters when we send snacks?",
        "Who needs special care when we order catering?",
    ],
    "hates phone calls and answers only by text": [
        "Who prefers written communication?",
        "Who should I message and not ring?",
        "Who doesn't like to talk on the phone?",
        "Who is best reached by SMS?",
        "Who will ignore my voicemail?",
    ],
    "is retiring at the end of the year": [
        "Who will soon leave the workforce?",
        "Who is ending their career?",
        "Which contact do we need a successor for?",
        "Who is about to stop working for good?",
        "Whose farewell party is coming up?",
    ],
    "is studying for a law degree in the evenings": [
        "Who is going to school part time?",
        "Who wants to become an attorney?",
        "Who takes night classes?",
        "Who is a student after work?",
        "Who is working on a legal qualification?",
    ],
    "collects old vinyl records": [
        "Who is into vintage music?",
        "Who has a turntable?",
        "Who would enjoy a classic album as a present?",
        "Who is a music collector?",
        "Who buys second hand LPs?",
    ],
}
MEANING_QUESTIONS = PROBLEMS | DOUBTS | PERSONAL

TOOLS = [
    "Zendesk", "HubSpot", "Freshdesk", "Intercom", "Pipedrive", "Zoho", "Monday", "Airtable",
    "Notion", "Trello",
]  # fmt: skip
SYSTEMS = [
    "Snowflake", "QuickBooks", "NetSuite", "Shopify", "Stripe", "Okta", "Workday", "Tableau",
    "Salesforce", "Xero",
]  # fmt: skip
EXACT_QUESTIONS = [
    "Who mentioned {what}?",
    "Which customers have a note about {what}?",
    "Who talked to us about {what}?",
    "Where does {what} come up?",
    "Show me the {what} accounts",
]


@dataclass(frozen=True)
class Topic:
    values: list[str]
    notes: list[str]  # different ways to write it down
    by_name: list[str]  # different ways to ask it about one person


TOPICS = {
    "problem": Topic(
        list(PROBLEMS),
        [
            "Discovery call with {who}. The main complaint is that {what}.",
            "{who} walked us through a normal week. Right now {what}.",
            "Asked {who} what hurts most. The answer was that {what}.",
        ],
        [
            "What problem does {name} want us to fix?",
            "What is {name}'s biggest pain point?",
            "What is going wrong at {name}'s company?",
        ],
    ),
    "doubt": Topic(
        list(DOUBTS),
        [
            "{who} is not convinced yet. The worry is that {what}.",
            "Pushback from {who} today: {what}.",
            "Went over the proposal with {who}, who pointed out that {what}.",
        ],
        [
            "What is holding {name} back from buying?",
            "What objection did {name} raise?",
            "Why hasn't {name} signed yet?",
        ],
    ),
    "personal": Topic(
        list(PERSONAL),
        [
            "Small talk with {who}, who {what}.",
            "Good to remember: {who} {what}.",
            "Chatted with {who} before the meeting. {who} {what}.",
        ],
        [
            "What do we know about {name} outside of work?",
            "What is something personal about {name}?",
            "What could I use for small talk with {name}?",
        ],
    ),
    "tool": Topic(
        TOOLS,
        [
            "{who} runs everything on {what} today and renews in the fall.",
            "{who} is also looking at {what} and has a trial open.",
            "The team of {who} moved to {what} last year.",
        ],
        [
            "Which competing product does {name} use or consider?",
            "Who are we up against at {name}'s company?",
            "What other tool is {name} using or trying?",
        ],
    ),
    "system": Topic(
        SYSTEMS,
        [
            "{who} will only sign if we connect to {what}.",
            "Technical call with {who}. Everything has to sync with {what}.",
            "{who} asked for a {what} integration before the pilot.",
        ],
        [
            "Which integration does {name} need?",
            "What do we have to connect to for {name}?",
            "What technical requirement does {name} have?",
        ],
    ),
}
ENDINGS = [
    "Sent a short recap afterwards.",
    "We agreed to talk again in two weeks.",
    "Two colleagues joined the call.",
    "The call ran over by ten minutes.",
    "Will loop in our sales engineer.",
    "",
]


@dataclass(frozen=True)
class Question:
    kind: str
    text: str
    right_notes: frozenset[int]
    about: str  # the person or the fact. Questions about the same thing pass or fail together.


@dataclass
class Dataset:
    questions: list[Question]
    notes_about: dict[str, dict[str, str]]  # person -> topic -> note text


async def load(session: AsyncSession, add_names: bool = True) -> Dataset:
    """Save the contacts and notes in an empty database and return the questions.

    add_names=False leaves the contact's name out of the search text, to show what it is worth.
    """
    pick = random.Random(7)
    everyone = [f"{first} {last}" for first in FIRST_NAMES for last in LAST_NAMES]
    contacts = [Contact(name=name) for name in pick.sample(everyone, CONTACTS)]
    session.add_all(contacts)
    await session.flush()  # gives the contacts their ids

    # Two notes per contact, on two different topics. There are 10 ways to pick two topics, so
    # every topic gets 200 notes and every fact ends up in 20 of them.
    pairs = list(combinations(TOPICS, 2))
    drafts = []
    for topic_name, topic in TOPICS.items():
        people = [c for i, c in enumerate(contacts) if topic_name in pairs[i % len(pairs)]]
        facts = topic.values * (len(people) // len(topic.values))
        pick.shuffle(facts)
        for contact, fact in zip(people, facts, strict=True):
            who = contact.name if pick.random() < 0.5 else contact.name.split()[0]
            body = pick.choice(topic.notes).format(who=who, what=fact)
            drafts.append((topic_name, contact, fact, f"{body} {pick.choice(ENDINGS)}".strip()))
    pick.shuffle(drafts)

    newest = datetime(2026, 12, 1, tzinfo=UTC)
    notes_with_fact: dict[str, list[Note]] = defaultdict(list)
    notes_about: dict[str, dict[str, Note]] = defaultdict(dict)
    for topic_name, contact, fact, text in drafts:
        note = Note(
            contact_id=contact.id,
            text=text,
            created_at=newest - timedelta(days=pick.randrange(180)),
            chunks=await make_chunks(text, contact.name if add_names else None),
        )
        session.add(note)
        notes_with_fact[fact].append(note)
        notes_about[contact.name][topic_name] = note
    await session.commit()

    questions = []
    for number, contact in enumerate(contacts[:NAME_QUESTIONS]):
        topic_name, note = sorted(notes_about[contact.name].items())[number // len(pairs) % 2]
        text = pick.choice(TOPICS[topic_name].by_name).format(name=contact.name)
        questions.append(Question("name", text, frozenset({note.id}), contact.name))
    for fact, texts in MEANING_QUESTIONS.items():
        right = frozenset(note.id for note in notes_with_fact[fact])
        questions += [Question("meaning", text, right, fact) for text in texts]
    for product in TOOLS + SYSTEMS:
        right = frozenset(note.id for note in notes_with_fact[product])
        questions += [
            Question("exact", text.format(what=product), right, product) for text in EXACT_QUESTIONS
        ]
    return Dataset(
        questions,
        {name: {t: note.text for t, note in notes.items()} for name, notes in notes_about.items()},
    )
