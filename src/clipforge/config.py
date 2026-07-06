from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from clipforge.models import Platform


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── LLM ──────────────────────────────────────────────────────────────────
    anthropic_api_key: Optional[str] = None
    llm_model: str = "claude-sonnet-4-6"

    # ── Transcription ─────────────────────────────────────────────────────────
    transcribe_backend: str = "groq"
    groq_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None

    # ── ffmpeg / captions ─────────────────────────────────────────────────────
    ffmpeg_binary: str = "ffmpeg"
    caption_font: str = "Impact"

    # ── Reframing ─────────────────────────────────────────────────────────────
    reframe_backend: str = "tool"

    # ── Local directories (CLI / dev) ─────────────────────────────────────────
    inbox_dir: Path = Path("./data/inbox")
    work_dir: Path = Path("./data/work")
    out_dir: Path = Path("./data/out")

    # ── Clip constraints ──────────────────────────────────────────────────────
    clip_min_s: int = 30
    clip_max_s: int = 60

    # ── Platforms ─────────────────────────────────────────────────────────────
    default_platforms: list[Platform] = list(Platform)

    # ── Database (SaaS) ───────────────────────────────────────────────────────
    # Format: postgresql+psycopg2://user:pass@host:5432/dbname
    database_url: str = ""

    # ── Storage / S3-compatible (SaaS) ────────────────────────────────────────
    # Works with Supabase Storage, Cloudflare R2, or AWS S3.
    # Leave blank to skip cloud storage (CLI / local dev).
    storage_endpoint_url: str = ""      # e.g. https://xyz.supabase.co/storage/v1/s3
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_bucket: str = "clipforge"

    # ── Auth (SaaS) ───────────────────────────────────────────────────────────
    # JWT secret from Supabase project settings → API → JWT secret
    supabase_jwt_secret: str = ""

    # ── Celery / Redis (SaaS) ─────────────────────────────────────────────────
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/0"

    @field_validator("default_platforms", mode="before")
    @classmethod
    def _parse_platforms(cls, v: object) -> object:
        if isinstance(v, str):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v

    @computed_field
    @property
    def storage_configured(self) -> bool:
        return bool(self.storage_endpoint_url and self.storage_access_key)
