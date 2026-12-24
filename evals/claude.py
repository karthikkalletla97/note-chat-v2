"""What the paid evals share: running many cases at once and adding up the cost."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from anthropic import APIError, AsyncAnthropic

from app.agent import AgentError
from app.config import settings

# Dollars per million tokens for Claude Opus 5.6 in December 2026.
PRICE_IN, PRICE_OUT = 4.00, 20.00
AT_ONCE = 4


def dollars(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000


def get_claude() -> AsyncAnthropic:
    if not settings.anthropic_api_key:
        raise SystemExit("ANTHROPIC_API_KEY is not set. Add it to .env.")
    return AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=5, timeout=120)


async def run_all(items: Iterable[Any], run: Callable[[Any], Awaitable[Any]]) -> list[Any]:
    """Run every item, a few at a time. One that fails gives its error text in place of a result."""
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(item: Any) -> Any:
        async with slots:
            try:
                return await run(item)
            except (AgentError, APIError) as error:
                return f"{type(error).__name__}: {error}"

    return await asyncio.gather(*(one(item) for item in items))
