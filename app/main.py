import logging
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

import anthropic
from anthropic import AsyncAnthropic
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache, graph, memory
from app.agent import AgentError
from app.config import settings
from app.db import create_tables, get_session, open_saver
from app.models import Contact, Note, Stage, Task
from app.search import make_chunks
from app.tracing import traced

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx2").setLevel(logging.WARNING)  # it logs every web request
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_tables()
    # Keeps questions that are waiting for approval, so they survive a restart.
    async with open_saver(settings.database_url) as saver:
        app.state.saver = saver
        yield


STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Note Chat v2", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@lru_cache
def get_claude() -> AsyncAnthropic:
    if not settings.anthropic_api_key:
        raise HTTPException(503, "ANTHROPIC_API_KEY is not set. Add it to .env and restart.")
    # The SDK already retries rate limits and server errors, waiting longer each time.
    claude = AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=3, timeout=60)
    return traced(claude)


def get_saver(request: Request) -> BaseCheckpointSaver:
    return request.app.state.saver


Session = Annotated[AsyncSession, Depends(get_session)]
Claude = Annotated[AsyncAnthropic, Depends(get_claude)]
Saver = Annotated[BaseCheckpointSaver, Depends(get_saver)]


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
    # Send back the one from the last reply to continue that chat. Leave it out to start a new one.
    conversation_id: UUID | None = None


class DecisionIn(BaseModel):
    approve: bool


class ChangeOut(BaseModel):
    tool: str
    input: Any
    description: str


class ToolCallOut(BaseModel):
    agent: str
    name: str
    input: Any
    output: str
    is_error: bool


class ChatOut(BaseModel):
    answer: str
    conversation_id: UUID | None = None
    plan: graph.Plan
    approval_id: str | None
    changes: list[ChangeOut]
    tool_calls: list[ToolCallOut]
    input_tokens: int
    output_tokens: int
    latency_ms: int


@app.get("/", include_in_schema=False)
async def chat_page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
async def health(session: Session) -> dict[str, str]:
    await session.execute(text("select 1"))
    # Redis being down is worth knowing, but the app still works, so the status stays ok.
    return {"status": "ok", "redis": "ok" if await cache.is_up() else "down"}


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
    contact = await session.get(Contact, body.contact_id) if body.contact_id is not None else None
    if body.contact_id is not None and contact is None:
        raise HTTPException(404, f"No contact has id {body.contact_id}")
    chunks = await make_chunks(body.text, contact.name if contact else None)
    note = Note(text=body.text, contact_id=body.contact_id, chunks=chunks)
    session.add(note)
    await session.commit()
    await cache.notes_changed()
    return NoteOut.model_validate(note)


@app.get("/tasks")
async def list_tasks(session: Session) -> list[TaskOut]:
    tasks = await session.scalars(select(Task).order_by(Task.id))
    return [TaskOut.model_validate(task) for task in tasks]


async def limit_questions(request: Request) -> None:
    # There is no login yet, so the caller's address is the best way to tell people apart.
    who = request.client.host if request.client else "unknown"
    if await cache.too_many_questions(who):
        raise HTTPException(
            429, "Too many questions. Try again in a minute.", headers={"Retry-After": "60"}
        )


@contextmanager
def claude_errors():
    """Turns a failed agent run into a clear HTTP error."""
    try:
        yield
    except AgentError as error:
        raise HTTPException(502, str(error)) from error
    except anthropic.AuthenticationError as error:
        raise HTTPException(502, "Claude rejected the API key. Check ANTHROPIC_API_KEY.") from error
    except anthropic.RateLimitError as error:
        raise HTTPException(503, "Claude is busy. Try again in a minute.") from error
    except anthropic.APIError as error:
        logger.exception("Claude API call failed")
        raise HTTPException(502, "The Claude API call failed.") from error


@app.post("/chat", dependencies=[Depends(limit_questions)])
async def chat(body: ChatIn, session: Session, claude: Claude, saver: Saver) -> ChatOut:
    """Ask something. If the reply has an approval_id, nothing is saved until you approve it."""
    conversation_id = str(body.conversation_id or uuid4())
    history = await memory.recall(session, conversation_id)
    with claude_errors():
        result = await graph.ask(claude, session, saver, body.question, history)
    await memory.remember(
        session, conversation_id, body.question, result.answer, result.approval_id
    )
    return ChatOut(**asdict(result), conversation_id=conversation_id)


@app.post("/approvals/{approval_id}")
async def decide(
    approval_id: str, body: DecisionIn, session: Session, claude: Claude, saver: Saver
) -> ChatOut:
    """Approve or cancel the changes from an earlier /chat reply."""
    try:
        with claude_errors():
            result = await graph.decide(claude, session, saver, approval_id, body.approve)
    except graph.NothingToApprove as error:
        raise HTTPException(409, "Nothing is waiting for approval with that id.") from error
    await memory.remember_decision(session, approval_id, result.answer)
    return ChatOut(**asdict(result))
