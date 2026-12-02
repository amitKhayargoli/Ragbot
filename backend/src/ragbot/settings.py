from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_url: str = "postgresql+asyncpg://ragbot_app:ragbot_app@127.0.0.1:15432/ragbot"
    migration_database_url: str = (
        "postgresql+asyncpg://ragbot_owner:ragbot_owner@127.0.0.1:15432/ragbot"
    )
    session_cookie_secure: bool = True
    storage_path: Path = Path("./data")
    ingestion_enabled: bool = False
    jina_api_key: str | None = None
    jina_reader_base_url: str = "https://r.jina.ai"
    jina_embeddings_url: str = "https://api.jina.ai/v1/embeddings"
    jina_embedding_model: str = "jina-embeddings-v5-omni-small"
    jina_embedding_dimensions: int = 1024
    jina_embedding_timeout_seconds: float = 120.0
    website_fetch_timeout_seconds: float = 15.0
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3.5:4b-q4_K_M"
    llm_context_length: int = 4096
    llm_timeout_seconds: float = 120.0
    llm_keep_alive: str = "-1"
    llm_reasoning_effort: str = "none"
    readiness_check_dependencies: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
