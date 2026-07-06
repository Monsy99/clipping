"""Stage 8 — package rendered clips + metadata into posting-ready folders.

Output structure:
  data/out/bundles/
    01_Title_Of_Clip/
      tiktok.mp4
      reels.mp4
      shorts.mp4
      facebook.mp4
      post_tiktok.txt       ← copy-paste-ready: title + description + hashtags
      post_reels.txt
      post_shorts.txt
      post_facebook.txt

Each post_*.txt file contains exactly what the user pastes when publishing.
"""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from clipforge.config import Settings
from clipforge.models import ClipBundle, ClipMetadata, Platform, RenderedClip

log = logging.getLogger(__name__)


def _safe_dirname(text: str, max_len: int = 45) -> str:
    """Convert a title into a safe, readable directory-name component."""
    name = re.sub(r"[^\w\s-]", "", text).strip()
    name = re.sub(r"[\s_-]+", "_", name)
    return name[:max_len].strip("_")


def _post_text(meta: ClipMetadata) -> str:
    """Build the exact text the user pastes when posting on a platform."""
    tags = " ".join(f"#{h}" for h in meta.hashtags)
    return f"{meta.title}\n\n{meta.description}\n\n{tags}\n"


def build_bundle(
    rendered: list[RenderedClip],
    metadata: list[ClipMetadata],
    clip_index: int,
    settings: Settings,
) -> ClipBundle:
    """Stage 8 — assemble one posting-ready folder for a single clip.

    Args:
        rendered:    All platform renders for this clip.
        metadata:    Platform metadata (title, description, hashtags).
        clip_index:  1-based position within the batch (used for folder prefix).
        settings:    Pipeline settings (out_dir, etc.)
    """
    if not rendered:
        raise ValueError("No rendered clips provided to build_bundle")

    candidate = rendered[0].candidate

    # Use the TikTok title for the folder name (most concise); fall back to first available
    best_title = next(
        (m.title for m in metadata if m.platform == Platform.tiktok),
        metadata[0].title if metadata else "clip",
    )
    folder_name = f"{clip_index:02d}_{_safe_dirname(best_title)}"
    bundle_dir  = settings.out_dir / "bundles" / folder_name
    bundle_dir.mkdir(parents=True, exist_ok=True)

    log.info("Building bundle %02d → bundles/%s/", clip_index, folder_name)

    # Copy each platform render into the bundle folder with a simple name
    render_by_platform = {r.platform: r for r in rendered}
    for platform, clip in render_by_platform.items():
        dest = bundle_dir / f"{platform.value}.mp4"
        if not dest.exists():
            shutil.copy2(clip.path, dest)
        log.info("  %s.mp4  (%.1f MB)", platform.value, dest.stat().st_size / 1_048_576)

    # Write one copy-paste text file per platform
    meta_by_platform = {m.platform: m for m in metadata}
    for platform, meta in meta_by_platform.items():
        txt_path = bundle_dir / f"post_{platform.value}.txt"
        txt_path.write_text(_post_text(meta), encoding="utf-8")

    log.info("  post text files written for %d platforms", len(meta_by_platform))

    primary = rendered[0]
    return ClipBundle(video=primary, metadata=metadata)
