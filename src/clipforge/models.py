from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field


class Word(BaseModel):
    text: str
    start: float
    end: float


class Transcript(BaseModel):
    words: list[Word]
    text: str
    language: str | None = None


class SourceVideo(BaseModel):
    path: Path
    source_id: str
    campaign_id: str | None = None
    duration_s: float | None = None


class ClipCandidate(BaseModel):
    source_id: str
    start_s: float
    end_s: float
    hook: str
    why_viral: str
    score: float
    title_idea: str | None = None


class Platform(StrEnum):
    tiktok = "tiktok"
    reels = "reels"
    shorts = "shorts"
    facebook = "facebook"


class RenderedClip(BaseModel):
    path: Path
    candidate: ClipCandidate
    platform: Platform
    width: int
    height: int
    duration_s: float


class ClipMetadata(BaseModel):
    title: str
    description: str
    hashtags: list[str]
    suggested_post_time: str | None = None
    platform: Platform


class ClipBundle(BaseModel):
    video: RenderedClip
    cover_frame: Path | None = None
    metadata: list[ClipMetadata] = Field(default_factory=list)


class PostRecord(BaseModel):
    id: str
    source_id: str
    campaign_id: str | None = None
    platform: Platform
    post_url: str | None = None
    posted_at: datetime | None = None
    views: int = 0
    earnings_usd: float = 0.0
