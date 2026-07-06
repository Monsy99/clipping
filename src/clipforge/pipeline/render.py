"""Stage 6 — encode the captioned clip to platform-specific specs.

All four platforms share 1080×1920 9:16 resolution; they differ in
compression quality and audio bitrate.  Output goes to
data/out/{source_id}_{start}_{end}_{platform}.mp4.
"""
from __future__ import annotations

import logging
from pathlib import Path

from clipforge.config import Settings
from clipforge.ffmpeg import run_ffmpeg
from clipforge.models import ClipCandidate, Platform, RenderedClip

log = logging.getLogger(__name__)

_PLATFORM_SPECS: dict[Platform, dict] = {
    Platform.tiktok: {
        "crf": 23,
        "preset": "medium",
        "fps": 30,
        "audio_bitrate": "128k",
    },
    Platform.reels: {
        "crf": 23,
        "preset": "medium",
        "fps": 30,
        "audio_bitrate": "128k",
    },
    Platform.shorts: {          # YouTube recommends slightly higher quality
        "crf": 21,
        "preset": "medium",
        "fps": 30,
        "audio_bitrate": "192k",
    },
    Platform.facebook: {
        "crf": 23,
        "preset": "medium",
        "fps": 30,
        "audio_bitrate": "128k",
    },
}


def render(
    captioned: Path,
    candidate: ClipCandidate,
    platform: Platform,
    settings: Settings,
) -> RenderedClip:
    """Stage 6 — encode the captioned (or reframed) clip to platform-specific specs.

    Input must already be 1080×1920.  Adds -movflags +faststart for
    web-optimised progressive playback.
    """
    slug     = f"{candidate.source_id}_{candidate.start_s:.0f}_{candidate.end_s:.0f}"
    out_path = settings.out_dir / f"{slug}_{platform.value}.mp4"

    if out_path.exists():
        log.info("  render cache hit: %s", out_path.name)
        return RenderedClip(
            path=out_path,
            candidate=candidate,
            platform=platform,
            width=1080,
            height=1920,
            duration_s=candidate.end_s - candidate.start_s,
        )

    settings.out_dir.mkdir(parents=True, exist_ok=True)
    spec = _PLATFORM_SPECS[platform]
    log.info("Rendering %s → %s", platform.value, out_path.name)

    run_ffmpeg(
        [
            "-y",
            "-i", str(captioned),
            "-c:v", "libx264",
            "-crf", str(spec["crf"]),
            "-preset", spec["preset"],
            "-r", str(spec["fps"]),
            # Safety scale in case input isn't exactly 1080×1920
            "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,"
                   "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black",
            "-c:a", "aac",
            "-b:a", spec["audio_bitrate"],
            "-movflags", "+faststart",
            str(out_path),
        ],
        ffmpeg_binary=settings.ffmpeg_binary,
    )

    size_mb = out_path.stat().st_size / 1_048_576
    log.info("  → %s (%.1f MB)", out_path.name, size_mb)

    return RenderedClip(
        path=out_path,
        candidate=candidate,
        platform=platform,
        width=1080,
        height=1920,
        duration_s=candidate.end_s - candidate.start_s,
    )
