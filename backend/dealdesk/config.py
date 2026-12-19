"""App settings, read from environment variables or backend/.env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://dealdesk:dealdesk@localhost:5432/dealdesk"
    test_database_url: str = (
        "postgresql+psycopg://dealdesk:dealdesk@localhost:5432/dealdesk_test"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
