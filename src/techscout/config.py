from functools import lru_cache
from typing import Literal
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TECHSCOUT_", env_file=".env", extra="ignore")
    backend: Literal["memory", "postgres"] = "memory"
    environment: Literal["development", "test", "production"] = "development"
    version: str = "0.7.0"
    port: int = Field(8080, ge=1, le=65535)
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    database_url: SecretStr = SecretStr("postgresql://techscout:techscout@localhost:5432/techscout")
    jwt_secret: SecretStr = SecretStr("")
    admin_email: str = "admin@example.test"
    admin_password: SecretStr = SecretStr("")
    openrouter_key: SecretStr = SecretStr("")
    openrouter_model: str = "google/gemini-3.1-flash-lite"
    ollama_url: str = ""
    ollama_model: str = ""
    ollama_web_key: SecretStr = SecretStr("")
    browser_search_url: str = ""
    gemini_search_key: SecretStr = SecretStr("")
    brave_search_key: SecretStr = SecretStr("")
    tavily_search_key: SecretStr = SecretStr("")
    parserdata_token: SecretStr = SecretStr("")
    gemini_search_model: str = "gemini-2.5-flash"
    cache_url: SecretStr = SecretStr("")
    broker_url: SecretStr = SecretStr("")
    async_import: bool = False
    import_max_attempts: int = Field(3, ge=1, le=8)
    probe_timeout: float = Field(1.0, gt=0, le=5)


@lru_cache
def get_settings() -> Settings:
    return Settings()
