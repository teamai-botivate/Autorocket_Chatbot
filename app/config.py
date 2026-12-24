"""Settings, read from environment variables only (no secrets in code)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _e(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str
    model: str
    database_url: str
    jwt_secret: str
    autorocket_api_url: str
    demo_mobile: str
    demo_password: str
    demo_access_key: str
    max_tool_steps: int
    max_rows: int
    export_max_rows: int
    statement_timeout_ms: int
    rate_limit_per_min: int
    cors_origin: str
    max_tokens: int
    assemblyai_api_key: str
    assemblyai_models: str
    max_upload_mb: int
    frame_ancestors: str
    image_hosts: str
    openai_model: str


@lru_cache
def get_settings() -> Settings:
    return Settings(
        anthropic_api_key=_e("ANTHROPIC_API_KEY"),
        model=_e("CLAUDE_MODEL", "claude-sonnet-5-5"),
        database_url=_e("DATABASE_URL"),
        jwt_secret=_e("JWT_SECRET"),
        autorocket_api_url=_e("AUTOROCKET_API_URL", "https://autobackend.autorocket.in/api").rstrip("/"),
        demo_mobile=_e("DEMO_MOBILE").replace(" ", ""),
        demo_password=os.environ.get("DEMO_PASSWORD", ""),
        demo_access_key=_e("DEMO_ACCESS_KEY"),
        max_tool_steps=int(_e("MAX_TOOL_STEPS", "8")),
        max_rows=int(_e("MAX_ROWS", "500")),
        export_max_rows=int(_e("EXPORT_MAX_ROWS", "20000")),
        statement_timeout_ms=int(_e("STATEMENT_TIMEOUT_MS", "15000")),
        rate_limit_per_min=int(_e("RATE_LIMIT_PER_MIN", "20")),
        cors_origin=_e("CORS_ORIGIN"),
        max_tokens=int(_e("MAX_TOKENS", "6000")),
        assemblyai_api_key=_e("ASSEMBLYAI_API_KEY"),
        assemblyai_models=_e("ASSEMBLYAI_SPEECH_MODELS", "universal-3-pro,universal-2"),
        max_upload_mb=50,  # hardcoded: 50 MB per message
        frame_ancestors=_e("FRAME_ANCESTORS"),
        image_hosts=_e("IMAGE_HOSTS"),
        openai_model=_e("OPENAI_MODEL", "gpt-4o"),
    )
