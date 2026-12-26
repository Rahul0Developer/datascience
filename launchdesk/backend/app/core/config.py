"""Application configuration via environment variables (12-factor)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "LaunchDesk API"
    ENV: str = "development"  # development | production
    DATABASE_URL: str = "sqlite:///./launchdesk.db"
    SECRET_KEY: str = "change-me-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24h
    DEMO_MODE: bool = True  # enables /api/demo seed + read-only demo user
    CORS_ORIGINS: str = "*"
    LLM_API_KEY: str = ""  # optional OpenAI-compatible key for AI task generation
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
