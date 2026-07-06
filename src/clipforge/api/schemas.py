"""FastAPI request / response schemas.

These are separate from the SQLModel DB models so the API contract
is explicit and never accidentally exposes internal fields.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


# ── Jobs ──────────────────────────────────────────────────────────────────────

class JobResponse(BaseModel):
    id:             UUID
    status:         str
    current_stage:  Optional[str]
    source_filename: str
    duration_s:     Optional[float]
    created_at:     datetime
    updated_at:     datetime
    clips_count:    int = 0

    model_config = {"from_attributes": True}


class JobListResponse(BaseModel):
    jobs:  list[JobResponse]
    total: int


# ── Clips ─────────────────────────────────────────────────────────────────────

class ClipResponse(BaseModel):
    id:         UUID
    job_id:     UUID
    start_s:    float
    end_s:      float
    hook:       str
    why_viral:  str
    score:      float
    title_idea: Optional[str]
    status:     str

    model_config = {"from_attributes": True}


class ClipPatchRequest(BaseModel):
    status: str  # "approved" | "rejected"


# ── Renders & Bundles ─────────────────────────────────────────────────────────

class RenderResponse(BaseModel):
    platform:    str
    download_url: str   # pre-signed S3 URL
    size_bytes:  Optional[int]


class BundleItemResponse(BaseModel):
    platform:         str
    post_title:       str
    post_description: str
    post_hashtags:    list[str]
    post_text:        str          # ready-to-paste string
    download_url:     Optional[str] = None


class ClipBundleResponse(BaseModel):
    clip_id:    UUID
    hook:       str
    score:      float
    platforms:  list[BundleItemResponse]
