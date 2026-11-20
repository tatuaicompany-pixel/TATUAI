"""Application settings loaded from environment variables.

Secrets (API keys, passwords, signing keys) are read exclusively from the
environment and are never hard-coded or exposed to the frontend.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "EduTrack"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    # Database (pluggable: sqlite for local demo, postgresql for production)
    database_url: str = "sqlite:///./edutrack.db"

    # Security
    secret_key: str = "dev-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    bcrypt_rounds: int = 12

    # CORS (comma separated origins)
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000"

    # AI — Qwen 27B (Phase 4)
    # NOTE: "Qwen 27B" is a commercial name; the real model id MUST be
    # confirmed with the provider. The value below is a placeholder.
    qwen_model_id: str = "Qwen/Qwen2.5-27B-Instruct"
    qwen_api_base_url: str = ""
    qwen_api_key: str = ""
    qwen_timeout_seconds: int = 60
    qwen_max_retries: int = 2
    qwen_max_input_chars: int = 12000

    # ASR — speech recognition (Phase 5, separate from the textual model)
    asr_provider: str = "whisper"
    asr_model: str = "base"
    asr_language: str = "pt"

    # Study session timer policy
    session_idle_timeout_minutes: int = 30
    session_max_duration_hours: int = 12
    session_heartbeat_interval_seconds: int = 60

    # Analytics — day bucketing timezone (avoids midnight boundary errors)
    app_timezone: str = "America/Sao_Paulo"

    # Demo data
    demo_mode_enabled: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
