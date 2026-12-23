"""The loop every agent uses: ask Claude, run the tools it asks for, send back results, repeat."""

import logging
from dataclasses import dataclass, field
from typing import Any

from anthropic import AsyncAnthropic
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.tools import run_tool, tool_definitions

logger = logging.getLogger(__name__)


class AgentError(Exception):
    """The agent could not finish the question."""


@dataclass
class ToolCall:
    agent: str
    name: str
    input: Any
    output: str
    is_error: bool


@dataclass
class AgentResult:
    answer: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


async def run_agent(
    claude: AsyncAnthropic,
    session: AsyncSession,
    name: str,
    system: str,
    message: str,
    tools: list[str],
    preview: bool = False,
) -> AgentResult:
    """Run one agent until it answers. It can use only the tools named in `tools`.

    With preview=True its tools describe the change and don't make it.
    """
    result = AgentResult()
    messages: list[Any] = [{"role": "user", "content": message}]

    for _ in range(settings.max_agent_turns):
        response = await claude.messages.create(
            model=settings.claude_model,
            max_tokens=16000,
            system=system,
            tools=tool_definitions(tools),
            messages=messages,
        )
        result.input_tokens += response.usage.input_tokens
        result.output_tokens += response.usage.output_tokens

        if response.stop_reason == "end_turn":
            result.answer = "".join(b.text for b in response.content if b.type == "text")
            return result

        if response.stop_reason != "tool_use":
            # Cut off or refused. Any tool call in it may be incomplete, so run none of them.
            raise AgentError(f"The {name} stopped early: {response.stop_reason}")

        # Claude has no memory between calls, so its own turn goes back in the history as is.
        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        # One at a time, because a database session can't run two queries at once.
        for block in response.content:
            if block.type != "tool_use":
                continue
            output, is_error = await run_tool(session, block.name, block.input, tools, preview)
            logger.info("agent=%s tool=%s is_error=%s", name, block.name, is_error)
            result.tool_calls.append(ToolCall(name, block.name, block.input, output, is_error))
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": output,
                    "is_error": is_error,
                }
            )
        messages.append({"role": "user", "content": tool_results})

    raise AgentError(f"The {name} had no answer after {settings.max_agent_turns} turns")
