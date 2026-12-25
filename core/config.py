"""Application configuration loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Owner identity
    owner_name: str = "Alex"
    owner_email: str = "alex@example.com"
    owner_phone: str = ""
    timezone: str = "Asia/Kolkata"

    # Server
    host: str = "127.0.0.1"
    port: int = 8000
    public_base_url: str = "http://localhost:8000"
    env: str = "development"

    # Data & adapters
    db_path: str = "data/janus.db"
    demo_db_path: str = "data/janus_demo.db"
    use_real_google: bool = False
    google_credentials_path: str = ""
    google_token_path: str = ""

    # Auth
    token_signing_secret: str = "dev-only-change-me-to-a-random-hex-secret-in-prod"
    owner_passcode_hash: str = ""
    demo_passcode_hash: str = ""
    dev_owner_passcode: str = "1234"
    dev_demo_passcode: str = "9999"

    # LLM
    llm_provider: str = "gemini"  # gemini | groq | mock
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Twilio (Phase 4)
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_validate_signature: bool = True

    # Voices
    stranger_tts_provider: str = "google"
    stranger_voice: str = "en-US-Neural2-F"
    owner_tts_provider: str = "google"
    owner_voice: str = "en-US-Neural2-D"

    # Abuse & quota limits
    max_call_seconds: int = 600
    max_tokens_per_call: int = 200000
    max_bookings_per_caller_per_day: int = 3
    max_auth_attempts: int = 3
    auth_lockout_seconds: int = 900
    blocked_numbers: str = ""

    @property
    def blocked_number_set(self) -> set[str]:
        return {n.strip() for n in self.blocked_numbers.split(",") if n.strip()}

    def ensure_data_dirs(self) -> None:
        for p in (self.db_path, self.demo_db_path):
            Path(p).parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
