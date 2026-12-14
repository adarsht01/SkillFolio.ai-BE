"""Typed application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Environment variables take precedence over `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "SkillFolio API"
    app_env: str = "local"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://skillfolio:skillfolio@localhost:5432/skillfolio"
    cors_origins: str = ""
    jwt_secret_key: str = "local-only-change-this-secret"
    llm_encryption_key: str = ""
    jina_embedding_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "JINA_EMBEDDEING_API_KEY", "JINA_EMBEDDING_API_KEY"
        ),
    )
    supabase_access_key_id: str = ""
    supabase_secret_access_key: str = ""
    supabase_endpoint: str = ""
    supabase_region: str = ""
    supabase_bucket_name: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse the comma-separated CORS origin environment setting."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cache settings so the process uses one consistent configuration."""
    return Settings()
