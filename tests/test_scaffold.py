"""Smoke tests — verifies scaffold wires up without errors.

These tests do NOT hit any external service or run pipeline logic.
They confirm that config loads, every model instantiates, and the CLI imports.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest


# ─── Config ──────────────────────────────────────────────────────────────────

def test_settings_loads_without_env():
    """Settings must be importable with no .env present."""
    from clipforge.config import Settings
    s = Settings()
    assert s.clip_min_s == 30
    assert s.clip_max_s == 60
    assert len(s.default_platforms) == 4


# ─── Models ──────────────────────────────────────────────────────────────────

def test_word():
    from clipforge.models import Word
    w = Word(text="hello", start=0.0, end=0.5)
    assert w.text == "hello"


def test_transcript():
    from clipforge.models import Transcript, Word
    t = Transcript(
        words=[Word(text="hi", start=0.0, end=0.3)],
        text="hi",
        language="en",
    )
    assert t.language == "en"


def test_source_video():
    from clipforge.models import SourceVideo
    v = SourceVideo(path=Path("/tmp/test.mp4"), source_id="abc123")
    assert v.campaign_id is None


def test_clip_candidate():
    from clipforge.models import ClipCandidate
    c = ClipCandidate(
        source_id="abc", start_s=10.0, end_s=45.0,
        hook="You won't believe this", why_viral="shock + relatability",
        score=0.92,
    )
    assert c.score == pytest.approx(0.92)


def test_platform_enum():
    from clipforge.models import Platform
    assert Platform.tiktok == "tiktok"
    assert set(Platform) == {"tiktok", "reels", "shorts", "facebook"}


def test_rendered_clip():
    from clipforge.models import ClipCandidate, Platform, RenderedClip
    candidate = ClipCandidate(
        source_id="x", start_s=0, end_s=30,
        hook="h", why_viral="v", score=0.5,
    )
    rc = RenderedClip(
        path=Path("/tmp/clip.mp4"),
        candidate=candidate,
        width=1080, height=1920, duration_s=30.0,
    )
    assert rc.height == 1920


def test_clip_metadata():
    from clipforge.models import ClipMetadata, Platform
    m = ClipMetadata(
        title="Test", description="desc",
        hashtags=["#viral"], platform=Platform.shorts,
    )
    assert m.platform == Platform.shorts


def test_clip_bundle():
    from clipforge.models import ClipBundle, ClipCandidate, RenderedClip
    candidate = ClipCandidate(
        source_id="y", start_s=5, end_s=35,
        hook="hook", why_viral="why", score=0.8,
    )
    rc = RenderedClip(
        path=Path("/tmp/out.mp4"), candidate=candidate,
        width=1080, height=1920, duration_s=30.0,
    )
    bundle = ClipBundle(video=rc)
    assert bundle.cover_frame is None
    assert bundle.metadata == []


def test_post_record():
    from clipforge.models import Platform, PostRecord
    pr = PostRecord(
        id="pr-1", source_id="src-1", platform=Platform.facebook,
        posted_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert pr.views == 0
    assert pr.earnings_usd == 0.0


# ─── CLI imports ─────────────────────────────────────────────────────────────

def test_cli_imports():
    from clipforge import cli  # noqa: F401 — just confirm it imports cleanly
    assert cli.app is not None


def test_pipeline_modules_import():
    from clipforge.pipeline import (  # noqa: F401
        caption,
        distribute,
        ingest,
        metadata,
        orchestrator,
        reframe,
        render,
        select,
        track,
        transcribe,
    )


def test_stage_stubs_raise_not_implemented():
    """Stages 7–9 (still stubs) must raise NotImplementedError, not any other error.
    Stages 1–6 are now real and tested separately / via live runs.
    """
    from clipforge.config import Settings
    from clipforge.models import (
        ClipBundle, ClipCandidate, ClipMetadata, Platform,
        RenderedClip, SourceVideo, Transcript,
    )
    from clipforge.pipeline import distribute, metadata, track

    settings = Settings()
    candidate = ClipCandidate(
        source_id="s", start_s=0, end_s=30,
        hook="h", why_viral="w", score=0.5,
    )
    transcript = Transcript(words=[], text="")
    clip_path = Path("/tmp/clip.mp4")
    rendered = RenderedClip(
        path=clip_path, candidate=candidate,
        width=1080, height=1920, duration_s=30.0,
    )
    clip_meta = ClipMetadata(
        title="t", description="d",
        hashtags=[], platform=Platform.tiktok,
    )
    bundle = ClipBundle(video=rendered)

    with pytest.raises(NotImplementedError): metadata.generate_metadata(candidate, transcript, settings)
    with pytest.raises(NotImplementedError): distribute.build_bundle([rendered], [clip_meta], settings)
    with pytest.raises(NotImplementedError): track.track(bundle, settings)
