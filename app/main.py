import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime
from functools import lru_cache
from typing import Annotated, Any

import anthropic
from anthropic import AsyncAnthropic
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import graph
from app.agent import AgentError
from app.config import settings
from app.db import create_tables, get_session
from app.models import Contact, Note, Stage, Task
from app.search import make_chunks

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx2").setLevel(logging.WARNING)  # it logs every web request
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await create_tables()
    yield


app = FastAPI(title="Note Chat v2", lifespan=lifespan)


@lru_cache
def get_claude() -> AsyncAnthropic:
    if not settings.anthropic_api_key:
        raise HTTPException(503, "ANTHROPIC_API_KEY is not set. Add it to .env and restart.")
    # The SDK already retries rate limits and server errors, waiting longer each time.
    return AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=60)


Session = Annotated[AsyncSession, Depends(get_session)]
Claude = Annotated[AsyncAnthropic, Depends(get_claude)]


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    company: str | None = None
    email: str | None = None
    stage: Stage = Stage.LEAD
    budget_usd: int | None = Field(default=None, ge=0, le=2_000_000_000)


class ContactOut(ContactIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NoteIn(BaseModel):
    text: str = Field(min_length=1)
    contact_id: int | None = None


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    contact_id: int | None
    due_date: date | None
    done: bool


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class ToolCallOut(BaseModel):
    agent: str
    name: str
    input: Any
    output: str
    is_error: bool


class ChatOut(BaseModel):
    answer: str
    tool_calls: list[ToolCallOut]
    input_tokens: int
    output_tokens: int
    latency_ms: int


@app.get("/health")
async def health(session: Session) -> dict[str, str]:
    await session.execute(text("select 1"))
    return {"status": "ok"}


@app.post("/contacts", status_code=201)
async def add_contact(body: ContactIn, session: Session) -> ContactOut:
    contact = Contact(**body.model_dump())
    session.add(contact)
    await session.commit()
    return ContactOut.model_validate(contact)


@app.get("/contacts")
async def list_contacts(session: Session) -> list[ContactOut]:
    contacts = await session.scalars(select(Contact).order_by(Contact.name))
    return [ContactOut.model_validate(contact) for contact in contacts]


@app.post("/notes", status_code=201)
async def add_note(body: NoteIn, session: Session) -> NoteOut:
    if body.contact_id is not None and await session.get(Contact, body.contact_id) is None:
        raise HTTPException(404, f"No contact has id {body.contact_id}")
    chunks = await make_chunks(body.text)
    note = Note(text=body.text, contact_id=body.contact_id, chunks=chunks)
    session.add(note)
    await session.commit()
    return NoteOut.model_validate(note)


@app.get("/tasks")
async def list_tasks(session: Session) -> list[TaskOut]:
    tasks = await session.scalars(select(Task).order_by(Task.id))
    return [TaskOut.model_validate(task) for task in tasks]


@app.post("/chat")
async def chat(body: ChatIn, session: Session, claude: Claude) -> ChatOut:
    try:
        result = await graph.ask(claude, session, body.question)
    except AgentError as error:
        raise HTTPException(502, str(error)) from error
    except anthropic.AuthenticationError as error:
        raise HTTPException(502, "Claude rejected the API key. Check ANTHROPIC_API_KEY.") from error
    except anthropic.RateLimitError as error:
        raise HTTPException(503, "Claude is busy. Try again in a minute.") from error
    except anthropic.APIError as error:
        logger.exception("Claude API call failed")
        raise HTTPException(502, "The Claude API call failed.") from error
    return ChatOut(**asdict(result))
