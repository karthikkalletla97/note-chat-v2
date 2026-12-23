"""The tools Claude can call.

A tool has three parts: an input model (what Claude must send), a description (when Claude should
use it) and a function (what our code does). Claude never touches the database. It asks for a tool
by name, and run_tool() checks the input and runs the function.
"""

import json
import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache, search
from app.models import Contact, Stage, Task
from app.redact import redact

logger = logging.getLogger(__name__)


class ToolError(Exception):
    """A problem Claude can fix or explain, such as an id that doesn't exist."""


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchNotesInput(ToolInput):
    query: str = Field(description="Words likely to appear in the note, including any names.")
    limit: int = Field(default=5, ge=1, le=20, description="How many notes to return.")


class FindContactsInput(ToolInput):
    text: str | None = Field(
        default=None, description="Part of a name or company. Leave out to list every contact."
    )


class FindTasksInput(ToolInput):
    contact_id: int | None = Field(
        default=None, description="The id from find_contacts. Leave out to list every task."
    )


class CompleteTasksInput(ToolInput):
    task_id: int = Field(description="The id from find_tasks.")


class UpdateContactInput(ToolInput):
    contact_id: int = Field(description="The id from find_contacts.")
    stage: Stage | None = Field(default=None, description="New deal stage.")
    budget_usd: int | None = Field(default=None, ge=0, description="New budget in whole dollars.")
    email: str | None = Field(default=None, description="New email address.")


class CreateTaskInput(ToolInput):
    title: str = Field(min_length=1, max_length=300, description="What needs to be done.")
    contact_id: int | None = Field(
        default=None, description="The id from find_contacts, if the task is about a contact."
    )
    due_date: date | None = Field(default=None, description="Due date as YYYY-MM-DD.")


def contact_to_dict(contact: Contact) -> dict[str, Any]:
    return {
        "id": contact.id,
        "name": contact.name,
        "company": contact.company,
        "email": contact.email,
        "stage": contact.stage,
        "budget_usd": contact.budget_usd,
    }


def task_to_dict(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "contact_id": task.contact_id,
        "due_date": task.due_date,
        "done": task.done,
        "created_at": task.created_at,
    }


async def get_contact(session: AsyncSession, contact_id: int) -> Contact:
    contact = await session.get(Contact, contact_id)
    if contact is None:
        raise ToolError(f"No contact has id {contact_id}. Use find_contacts to get the right id.")
    return contact


async def get_task(session: AsyncSession, task_id: int) -> Task:
    task = await session.get(Task, task_id)
    if task is None:
        raise ToolError(f"No Task has id {task_id}. Use find_tasks to get the right id.")
    return task


async def search_notes(session: AsyncSession, args: SearchNotesInput) -> Any:
    async def run() -> list[dict[str, Any]]:
        hits = await search.search_notes(session, args.query, args.limit)
        return [
            {
                "note_id": hit.note_id,
                "contact_id": hit.contact_id,
                "date": hit.created_at.date().isoformat(),
                "text": hit.text,
            }
            for hit in hits
        ]

    return await cache.cached_search(args.query, args.limit, run)


async def find_contacts(session: AsyncSession, args: FindContactsInput) -> Any:
    query = select(Contact).order_by(Contact.name)
    if args.text:
        query = query.where(
            or_(
                Contact.name.icontains(args.text, autoescape=True),
                Contact.company.icontains(args.text, autoescape=True),
            )
        )
    return [contact_to_dict(contact) for contact in await session.scalars(query)]


async def find_tasks(session: AsyncSession, args: FindTasksInput) -> Any:
    query = select(Task).where(Task.done.is_(False)).order_by(Task.due_date)
    if args.contact_id is not None:
        query = query.where(Task.contact_id == args.contact_id)
    return [task_to_dict(task) for task in await session.scalars(query)]


async def update_contact(session: AsyncSession, args: UpdateContactInput) -> Any:
    changes = args.model_dump(exclude={"contact_id"}, exclude_none=True)
    if not changes:
        raise ToolError("Nothing to change. Send at least one of stage, budget_usd or email.")
    contact = await get_contact(session, args.contact_id)
    for field, value in changes.items():
        setattr(contact, field, value)
    await session.commit()
    return contact_to_dict(contact)


async def create_task(session: AsyncSession, args: CreateTaskInput) -> Any:
    if args.contact_id is not None:
        await get_contact(session, args.contact_id)
    task = Task(title=args.title, contact_id=args.contact_id, due_date=args.due_date)
    session.add(task)
    await session.commit()
    return {"id": task.id, "title": task.title, "due_date": task.due_date}


async def complete_task(session: AsyncSession, args: CompleteTasksInput) -> Any:
    task = await get_task(session, args.task_id)
    task.done = True
    await session.commit()
    return task_to_dict(task)


# Previews say what a change will do, in words a person can check. They read the real record, so the
# person approves what the code will do and not what Claude says it will do. They change nothing.


async def preview_update_contact(session: AsyncSession, args: UpdateContactInput) -> str:
    contact = await get_contact(session, args.contact_id)
    changes = args.model_dump(exclude={"contact_id"}, exclude_none=True)
    if not changes:
        raise ToolError("Nothing to change. Send at least one of stage, budget_usd or email.")
    parts = [f"{field} from {getattr(contact, field)} to {new}" for field, new in changes.items()]
    return f"Change {contact.name}: {', '.join(parts)}"


async def preview_create_task(session: AsyncSession, args: CreateTaskInput) -> str:
    text = f'Add task "{args.title}"'
    if args.contact_id is not None:
        text += f" for {(await get_contact(session, args.contact_id)).name}"
    return f"{text}, due {args.due_date}" if args.due_date else text


async def preview_complete_task(session: AsyncSession, args: CompleteTasksInput) -> str:
    return f'Mark task "{(await get_task(session, args.task_id)).title}" as done'


@dataclass
class Tool:
    description: str
    input_model: type[ToolInput]
    run: Callable[[AsyncSession, Any], Awaitable[Any]]
    changes_data: bool = False
    # Every tool that changes data needs one.
    preview: Callable[[AsyncSession, Any], Awaitable[str]] | None = None


TOOLS: dict[str, Tool] = {
    "search_notes": Tool(
        "Search the text of customer notes. Use this for anything said or done in meetings and "
        "calls: pain points, timelines, next steps, who attended.",
        SearchNotesInput,
        search_notes,
    ),
    "find_contacts": Tool(
        "Look up contacts with their id, company, email, deal stage and budget. Use this to get "
        "the id before update_contact or create_task, or to compare contacts.",
        FindContactsInput,
        find_contacts,
    ),
    "find_tasks": Tool(
        "List open follow up tasks, for one contact or for everyone. Use this to see what still "
        "needs doing, or to get the task id before complete_task.",
        FindTasksInput,
        find_tasks,
    ),
    "update_contact": Tool(
        "Change a contact's stage, budget or email. Use only when the user asks for the change.",
        UpdateContactInput,
        update_contact,
        changes_data=True,
        preview=preview_update_contact,
    ),
    "create_task": Tool(
        "Create a follow up task. Use only when the user asks for a task or reminder.",
        CreateTaskInput,
        create_task,
        changes_data=True,
        preview=preview_create_task,
    ),
    "complete_task": Tool(
        "Mark a task as done. Use only when the user asks for a task to be done or completed.",
        CompleteTasksInput,
        complete_task,
        changes_data=True,
        preview=preview_complete_task,
    ),
}


READ_TOOLS = [name for name, tool in TOOLS.items() if not tool.changes_data]
WRITE_TOOLS = [name for name, tool in TOOLS.items() if tool.changes_data]


def tool_definitions(names: Collection[str] = TOOLS) -> list[dict[str, Any]]:
    """The named tools in the shape the Claude API expects."""
    return [
        {
            "name": name,
            "description": tool.description,
            "input_schema": tool.input_model.model_json_schema(),
        }
        for name, tool in TOOLS.items()
        if name in names
    ]


async def run_tool(
    session: AsyncSession,
    name: str,
    raw_input: Any,
    allowed: Collection[str] = TOOLS,
    preview: bool = False,
) -> tuple[str, bool]:
    """Run one tool, if it is allowed. Returns (text for Claude, is_error).

    With preview=True it checks the input and describes the change, but doesn't make it.

    Errors go back to Claude as text instead of crashing the request, so it can fix its input and
    try again, or tell the user what went wrong.
    """
    tool = TOOLS.get(name)
    if tool is None or name not in allowed:
        return f"There is no tool called {name}.", True
    try:
        run = tool.preview if preview else tool.run
        result = await run(session, tool.input_model.model_validate(raw_input))
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        return "Invalid input. " + "; ".join(problems), True
    except ToolError as error:
        return str(error), True
    except Exception:
        # Log the details for us. Don't show database internals to the model.
        logger.exception("Tool %s failed", name)
        await session.rollback()
        return f"{name} failed because of an internal error.", True
    text = result if isinstance(result, str) else json.dumps(result, default=str)
    return redact(text), False
