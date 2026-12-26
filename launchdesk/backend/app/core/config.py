"""Application configuration via environment variables (12-factor)."""
import logging
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("launchdesk.config")

_DEV_SECRET = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "LaunchDesk API"
    ENV: str = "development"  # development | production
    DATABASE_URL: str = "sqlite:///./launchdesk.db"
    SECRET_KEY: str = _DEV_SECRET  # MUST be set via env in production
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24h
    DEMO_MODE: bool = True  # enables /api/demo seed + read-only demo user
    CORS_ORIGINS: str = "*"
    ALLOW_PRIVATE_WEBHOOKS: bool = False  # dev/test only; blocks localhost targets by default
    LLM_API_KEY: str = ""  # optional OpenAI-compatible key for AI task generation
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.ENV.lower() == "production":
        if s.SECRET_KEY == _DEV_SECRET:
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value when ENV=production"
            )
        if "*" in s.cors_origin_list:
            log.warning("CORS_ORIGINS='*' in production: credentials will not be sent cross-origin. "
                        "Set explicit origins.")
    return s


settings = get_settings()
