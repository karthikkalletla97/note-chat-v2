"""Redis does two jobs: it remembers recent searches, and it limits questions per minute.

The app must keep working without it. If Redis is down, searches run as normal and the limit is off.
"""

import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)

SEARCH_TTL_SECONDS = 600
VERSION_KEY = "notes:version"

# Short timeouts, because a slow cache is worse than no cache.
redis = Redis.from_url(
    settings.redis_url, decode_responses=True, socket_timeout=0.5, socket_connect_timeout=0.5
)


async def is_up() -> bool:
    try:
        return bool(await redis.ping())
    except RedisError:
        return False


async def cached_search(query: str, limit: int, search: Callable[[], Awaitable[Any]]) -> Any:
    """Return the saved result for this search, or run it and save the result."""
    try:
        # Read before searching. If a note arrives during the search, this result is saved under
        # the old version, where nobody looks again.
        version = await redis.get(VERSION_KEY) or "0"
        question = hashlib.sha256(f"{limit}:{query}".encode()).hexdigest()
        key = f"search:{version}:{question}"
        saved = await redis.get(key)
    except RedisError as error:
        logger.warning("Redis is down, searching without the cache: %s", error)
        return await search()

    if saved is not None:
        logger.info("search cache hit")
        return json.loads(saved)
    result = await search()
    try:
        await redis.set(key, json.dumps(result, default=str), ex=SEARCH_TTL_SECONDS)
    except RedisError as error:
        logger.warning("Could not save the search: %s", error)
    return result


async def notes_changed() -> None:
    """Call after saving a note. A new version means every saved search is ignored from now on."""
    try:
        await redis.incr(VERSION_KEY)
    except RedisError as error:
        logger.warning("Redis is down, old searches may show for 10 minutes: %s", error)


async def too_many_questions(who: str) -> bool:
    """Count this question and say if `who` is over the limit for the current minute."""
    key = f"rate:{who}:{int(time.time() // 60)}"
    try:
        async with redis.pipeline(transaction=True) as pipe:
            count, _ = await pipe.incr(key).expire(key, 60).execute()
    except RedisError as error:
        logger.warning("Redis is down, the question limit is off: %s", error)
        return False
    return count > settings.questions_per_minute
