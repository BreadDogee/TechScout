from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TECHSCOUT_", env_file=".env", extra="forbid")
    environment: Literal["development", "test", "production"] = "development"
    version: str = "0.3.0"
    port: int = Field(8080, ge=1, le=65535)
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    database_url: SecretStr = SecretStr("postgresql://techscout:techscout@localhost:5432/techscout")


@lru_cache
def get_settings() -> Settings:
    return Settings()
