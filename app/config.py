from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables, or from a .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/notechat"
    redis_url: str = "redis://localhost:6379"
    questions_per_minute: int = 10
    anthropic_api_key: str | None = None
    claude_model: str = "claude-opus-5-6"
    # Traces go to LangSmith only when this is set.
    langsmith_api_key: str | None = None
    langsmith_project: str = "note-chat-v2"
    # Most Claude calls allowed for one agent. Stops a confused agent from looping forever.
    max_agent_turns: int = 8


settings = Settings()
