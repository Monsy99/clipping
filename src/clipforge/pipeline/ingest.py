from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from clipforge.config import Settings
from clipforge.ffmpeg import run_ffprobe
from clipforge.models import SourceVideo

log = logging.getLogger(__name__)


def _video_duration(path: Path, ffmpeg_binary: str = "ffmpeg") -> float | None:
    """Return duration in seconds using ffprobe, or None if unavailable."""
    try:
        result = run_ffprobe(
            ["-v", "quiet", "-print_format", "json", "-show_format", str(path)],
            ffmpeg_binary=ffmpeg_binary,
        )
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except Exception as exc:
        log.warning("ffprobe failed, duration unknown: %s", exc)
    return None


def _source_id(path: Path) -> str:
    """Stable ID: sha1 of the absolute path string (fast, no file read)."""
    return hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:12]


def ingest(source_ref: str, settings: Settings) -> SourceVideo:
    """Stage 1 — resolve source_ref to a local SourceVideo.

    Accepts a local file path (absolute or relative to inbox_dir).
    Validates the file exists and is a recognised video extension.
    Extracts duration via ffprobe.
    """
    VALID_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

    path = Path(source_ref)

    # If not absolute / doesn't exist as-is, try inbox_dir
    if not path.exists():
        candidate = settings.inbox_dir / source_ref
        if candidate.exists():
            path = candidate
        else:
            raise FileNotFoundError(
                f"Source video not found: '{source_ref}'. "
                f"Tried as-is and under {settings.inbox_dir}."
            )

    path = path.resolve()

    if path.suffix.lower() not in VALID_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{path.suffix}'. "
            f"Supported: {', '.join(sorted(VALID_EXTENSIONS))}"
        )

    source_id = _source_id(path)
    duration = _video_duration(path, settings.ffmpeg_binary)

    log.info("Ingested: %s  (id=%s, duration=%ss)", path.name, source_id, duration)

    return SourceVideo(
        path=path,
        source_id=source_id,
        duration_s=duration,
    )
