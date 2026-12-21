from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_url: str = "mysql+asyncmy://ragbot_app:ragbot_app@127.0.0.1:13306/ragbot"
    session_cookie_secure: bool = True
    storage_path: Path = Path("./data")
    ingestion_enabled: bool = False
    jina_api_key: str | None = None
    jina_reader_base_url: str = "https://r.jina.ai"
    reader_timeout_seconds: float = 120.0
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_embedding_model: str = "qwen3-embedding:4b"
    embedding_dimension: int = 1024
    ollama_embedding_timeout_seconds: float = 120.0
    ollama_embedding_batch_size: int = 16
    website_fetch_timeout_seconds: float = 15.0
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3.5:4b-q4_K_M"
    llm_context_length: int = 4096
    llm_timeout_seconds: float = 120.0
    llm_keep_alive: str = "-1"
    llm_reasoning_effort: str = "none"
    llm_context_safety_margin_tokens: int = 192
    llm_history_max_messages: int = 6
    llm_history_max_tokens: int = 600
    retrieval_result_count: int = 6
    retrieval_relevance_threshold: float = 0.25
    retrieval_max_question_length: int = 2000
    retrieval_max_context_characters: int = 6000
    readiness_check_dependencies: bool = False
    pdf_max_bytes: int = 20 * 1024 * 1024
    pdf_max_pages: int = 500
    pdf_min_page_chars: int = 40


@lru_cache
def get_settings() -> Settings:
    return Settings()
