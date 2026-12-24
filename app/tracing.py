"""Sends each step of a question to LangSmith, so you can see what every agent did.

Off unless LANGSMITH_API_KEY is set. Personal details are removed before anything is sent.
"""

from functools import lru_cache

from anthropic import AsyncAnthropic
from langsmith import Client, tracing_context
from langsmith.anonymizer import create_anonymizer
from langsmith.wrappers import wrap_anthropic

from app.config import settings
from app.redact import redact_for_traces


@lru_cache
def get_langsmith() -> Client | None:
    if not settings.langsmith_api_key:
        return None
    return Client(
        api_key=settings.langsmith_api_key,
        api_url=settings.langsmith_endpoint,
        anonymizer=create_anonymizer(lambda text, _path: redact_for_traces(text)),
    )


def traced(claude: AsyncAnthropic) -> AsyncAnthropic:
    """Adds every Claude call to the trace."""
    client = get_langsmith()
    return wrap_anthropic(claude, tracing_extra={"client": client}) if client else claude


def trace():
    """Use as `with trace():` around the work to record."""
    client = get_langsmith()
    return tracing_context(
        enabled=client is not None, client=client, project_name=settings.langsmith_project
    )
