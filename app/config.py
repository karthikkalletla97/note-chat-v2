from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url


class Settings(BaseSettings):
    """Read from environment variables, or from a .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/notechat"
    # On AWS the password comes separately, from Secrets Manager.
    database_password: str | None = None
    redis_url: str = "redis://localhost:6379"
    questions_per_minute: int = 10
    anthropic_api_key: str | None = None
    claude_model: str = "claude-opus-5-6"
    # Traces go to LangSmith only when this is set.
    langsmith_api_key: str | None = None
    # Only for accounts outside the default US region. examples/check_langsmith.py finds it.
    langsmith_endpoint: str | None = None
    langsmith_project: str = "note-chat-v2"
    # Most Claude calls allowed for one agent. Stops a confused agent from looping forever.
    max_agent_turns: int = 8

    @model_validator(mode="after")
    def add_password(self) -> Self:
        if self.database_password:
            url = make_url(self.database_url).set(password=self.database_password)
            self.database_url = url.render_as_string(hide_password=False)
        return self


settings = Settings()
