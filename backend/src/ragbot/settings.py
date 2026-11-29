from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    database_url: str = "postgresql+asyncpg://ragbot:ragbot@127.0.0.1:5432/ragbot"
    migration_database_url: str = "postgresql+asyncpg://ragbot:ragbot@127.0.0.1:5432/ragbot"
    redis_queue_url: str = "redis://127.0.0.1:6379/0"
    minio_endpoint: str = "http://127.0.0.1:9000"
    minio_bucket: str = "ragbot"
    readiness_check_dependencies: bool = False
    otel_exporter_otlp_endpoint: str | None = None
    firecrawl_api_url: str = "http://127.0.0.1:3002"
    firecrawl_cloud: str = Field(default="off", pattern="^(off|auto|search)$")


@lru_cache
def get_settings() -> Settings:
    return Settings()
