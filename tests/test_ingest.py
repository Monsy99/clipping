"""Tests for Stage 1 — ingest."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from clipforge.config import Settings
from clipforge.pipeline.ingest import ingest, _source_id


# ─── _source_id ──────────────────────────────────────────────────────────────

def test_source_id_is_stable():
    p = Path("/some/path/video.mp4")
    assert _source_id(p) == _source_id(p)
    assert len(_source_id(p)) == 12


def test_source_id_differs_for_different_paths():
    assert _source_id(Path("/a/video.mp4")) != _source_id(Path("/b/video.mp4"))


# ─── ingest ──────────────────────────────────────────────────────────────────

def test_ingest_real_file(tmp_path):
    """Ingest a dummy .mp4 file (no real video content needed for stage 1)."""
    video = tmp_path / "test.mp4"
    video.write_bytes(b"\x00" * 100)  # empty-ish file — ffprobe will fail gracefully

    s = Settings(inbox_dir=tmp_path, work_dir=tmp_path / "work", out_dir=tmp_path / "out")
    result = ingest(str(video), s)

    assert result.path == video.resolve()
    assert len(result.source_id) == 12
    assert result.duration_s is None  # ffprobe can't read a dummy file — that's fine


def test_ingest_via_inbox_dir(tmp_path):
    """Ingest by filename only — should resolve via inbox_dir."""
    video = tmp_path / "myvideo.mp4"
    video.write_bytes(b"\x00" * 100)

    s = Settings(inbox_dir=tmp_path, work_dir=tmp_path / "work", out_dir=tmp_path / "out")
    result = ingest("myvideo.mp4", s)

    assert result.path.name == "myvideo.mp4"


def test_ingest_missing_file_raises(tmp_path):
    s = Settings(inbox_dir=tmp_path, work_dir=tmp_path / "work", out_dir=tmp_path / "out")
    with pytest.raises(FileNotFoundError):
        ingest("nonexistent.mp4", s)


def test_ingest_wrong_extension_raises(tmp_path):
    f = tmp_path / "document.pdf"
    f.write_bytes(b"\x00")
    s = Settings(inbox_dir=tmp_path, work_dir=tmp_path / "work", out_dir=tmp_path / "out")
    with pytest.raises(ValueError, match="Unsupported file type"):
        ingest(str(f), s)
