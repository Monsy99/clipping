from __future__ import annotations

import logging
from pathlib import Path

from clipforge.config import Settings
from clipforge.ffmpeg import get_video_info, run_ffmpeg
from clipforge.models import ClipCandidate, SourceVideo
from clipforge.pipeline.face import analyze_face_trajectory, build_crop_x_expr

log = logging.getLogger(__name__)


def _clip_slug(source_id: str, candidate: ClipCandidate) -> str:
    return f"{source_id}_{candidate.start_s:.0f}_{candidate.end_s:.0f}"


def reframe(
    video: SourceVideo,
    candidate: ClipCandidate,
    settings: Settings,
) -> Path:
    """Stage 4 — cut the clip window and reframe to 9:16 vertical (1080x1920).

    Analyzes face positions every 2 seconds throughout the clip, fills gaps
    from adjacent detections, smooths the trajectory, and encodes with a
    time-varying crop expression so the frame follows the active speaker.
    Falls back to a static centre crop if no faces are detected at all.
    """
    slug     = _clip_slug(video.source_id, candidate)
    out_path = settings.work_dir / f"{slug}_reframed.mp4"

    if out_path.exists():
        log.info("  reframe cache hit: %s", out_path.name)
        return out_path

    settings.work_dir.mkdir(parents=True, exist_ok=True)
    duration = candidate.end_s - candidate.start_s

    log.info(
        "Reframing %.0fs–%.0fs (%.0fs)  →  %s",
        candidate.start_s, candidate.end_s, duration, out_path.name,
    )

    info   = get_video_info(video.path, settings.ffmpeg_binary)
    crop_w = int(info["height"] * 9 / 16)   # width of the 9:16 strip in source pixels

    trajectory = analyze_face_trajectory(
        video.path,
        candidate.start_s,
        candidate.end_s,
        video_width=info["width"],
        ffmpeg_binary=settings.ffmpeg_binary,
    )

    x_expr = build_crop_x_expr(trajectory, info["width"], crop_w)
    vf     = f"crop={crop_w}:{info['height']}:{x_expr}:0,scale=1080:1920"

    log.info("  face tracking: %d samples collected", len(trajectory))

    run_ffmpeg(
        [
            "-y",
            "-ss", f"{candidate.start_s:.3f}",
            "-i", str(video.path),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-c:v", "libx264",
            "-crf", "18",
            "-preset", "fast",
            "-r", "30",
            "-c:a", "aac",
            "-b:a", "192k",
            str(out_path),
        ],
        ffmpeg_binary=settings.ffmpeg_binary,
    )

    log.info("  → %s (%.1f MB)", out_path.name, out_path.stat().st_size / 1_048_576)
    return out_path
