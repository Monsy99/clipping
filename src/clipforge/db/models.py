"""SQLModel table definitions for the ClipForge SaaS database.

Each Job maps to one uploaded source video.
Each Clip is a selected candidate within a Job.
Each Render is one platform-encoded video file for a Clip.
Each BundleItem is the post copy (title, description, hashtags) for a Clip × Platform pair.

Tables are created automatically on first API startup via create_all().
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import UUID

import sqlalchemy as sa
from sqlmodel import Column, Field, Relationship, SQLModel


class JobStatus(str, Enum):
    pending    = "pending"
    processing = "processing"
    done       = "done"
    failed     = "failed"


class ClipStatus(str, Enum):
    pending  = "pending"
    approved = "approved"
    rejected = "rejected"
    rendered = "rendered"


# ── Job ───────────────────────────────────────────────────────────────────────

class Job(SQLModel, table=True):
    __tablename__ = "jobs"

    id:               UUID       = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id:          UUID       = Field(index=True)
    source_filename:  str
    source_id:        Optional[str]   = None   # filled after ingest
    status:           JobStatus        = JobStatus.pending
    current_stage:    Optional[str]   = None   # human-readable stage name
    error_message:    Optional[str]   = None
    storage_prefix:   Optional[str]   = None   # e.g. "jobs/{id}/"
    duration_s:       Optional[float] = None
    celery_task_id:   Optional[str]   = None
    created_at:       datetime         = Field(default_factory=datetime.utcnow)
    updated_at:       datetime         = Field(default_factory=datetime.utcnow)

    clips: list["Clip"] = Relationship(
        back_populates="job",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


# ── Clip ──────────────────────────────────────────────────────────────────────

class Clip(SQLModel, table=True):
    __tablename__ = "clips"

    id:         UUID        = Field(default_factory=uuid.uuid4, primary_key=True)
    job_id:     UUID        = Field(foreign_key="jobs.id", index=True)
    source_id:  str
    start_s:    float
    end_s:      float
    hook:       str
    why_viral:  str
    score:      float
    title_idea: Optional[str] = None
    status:     ClipStatus     = ClipStatus.pending
    created_at: datetime        = Field(default_factory=datetime.utcnow)

    job:          Optional[Job]        = Relationship(back_populates="clips")
    renders:      list["Render"]       = Relationship(
        back_populates="clip",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    bundle_items: list["BundleItem"]   = Relationship(
        back_populates="clip",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


# ── Render ────────────────────────────────────────────────────────────────────

class Render(SQLModel, table=True):
    __tablename__ = "renders"

    id:           UUID      = Field(default_factory=uuid.uuid4, primary_key=True)
    clip_id:      UUID      = Field(foreign_key="clips.id", index=True)
    platform:     str                  # tiktok | reels | shorts | facebook
    storage_path: str                  # S3 key for the rendered mp4
    size_bytes:   Optional[int] = None
    created_at:   datetime      = Field(default_factory=datetime.utcnow)

    clip: Optional[Clip] = Relationship(back_populates="renders")


# ── BundleItem ────────────────────────────────────────────────────────────────

class BundleItem(SQLModel, table=True):
    __tablename__ = "bundle_items"

    id:               UUID      = Field(default_factory=uuid.uuid4, primary_key=True)
    clip_id:          UUID      = Field(foreign_key="clips.id", index=True)
    platform:         str
    post_title:       str
    post_description: str
    post_hashtags:    list[str] = Field(
        default_factory=list,
        sa_column=Column(sa.JSON, nullable=False, server_default="[]"),
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)

    clip: Optional[Clip] = Relationship(back_populates="bundle_items")
