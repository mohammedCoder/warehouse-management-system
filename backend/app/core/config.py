from functools import lru_cache

import json

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_cors_origins(v: str) -> list[str]:
    """Parse CORS origins from comma-separated string or JSON array string."""
    v = v.strip()
    # Try JSON array first
    if v.startswith("[") and v.endswith("]"):
        try:
            parsed = json.loads(v)
            if isinstance(parsed, list):
                return [str(o) for o in parsed]
        except json.JSONDecodeError:
            pass
    # Fall back to comma-separated list
    return [origin.strip() for origin in v.split(",") if origin.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Warehouse Management System"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str
    jwt_secret_key: str = Field(min_length=32)
    session_cookie_name: str = "wms_session"
    session_ttl_hours: int = Field(default=12, ge=1, le=168)
    session_cookie_secure: bool = False
    session_cookie_samesite: str = "lax"

    @validator("cors_origins", pre=True)
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            return _parse_cors_origins(v)
        return [_parse_cors_origins("http://localhost:8080,http://127.0.0.1:8080,http://localhost:5173,http://127.0.0.1:5173")]

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:5173", "http://127.0.0.1:5173"])


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
