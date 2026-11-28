from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables only."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://careeros:careeros@localhost:5433/careeros"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = Field(default="unsafe-development-only")
    cors_origins: str = "http://localhost:5173"
    embedding_model: str | None = None
    embedding_dimension: int = 768


@lru_cache
def get_settings() -> Settings:
    return Settings()
