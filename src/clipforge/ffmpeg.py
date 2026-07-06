"""Thin wrapper around the ffmpeg binary.

All pipeline stages import `run_ffmpeg` from here rather than calling
subprocess.run(["ffmpeg", ...]) directly. This ensures every invocation
uses the same binary and makes it trivial to swap in a different build.

Binary resolution order:
1. If `ffmpeg_binary` is set to anything other than the sentinel "ffmpeg",
   use that path exactly (e.g. FFMPEG_BINARY=/custom/path in .env).
2. Otherwise, use `static-ffmpeg`'s bundled binary — a full static build
   that includes libass, libfreetype, and all major codecs. This means no
   system ffmpeg install is required on any platform.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence

_SENTINEL = "ffmpeg"  # default value — triggers auto-resolution


def _resolve(ffmpeg_binary: str) -> str:
    """Return the actual ffmpeg path to use."""
    if ffmpeg_binary != _SENTINEL:
        return ffmpeg_binary
    try:
        from static_ffmpeg import run as _sf
        ff, _ = _sf.get_or_fetch_platform_executables_else_raise()
        return str(ff)
    except Exception:
        return _SENTINEL


def _resolve_ffprobe(ffmpeg_binary: str) -> str:
    """Return the ffprobe binary that matches the resolved ffmpeg."""
    if ffmpeg_binary != _SENTINEL:
        # If the user pointed to a custom binary, ffprobe lives alongside it.
        return str(Path(ffmpeg_binary).parent / "ffprobe")
    try:
        from static_ffmpeg import run as _sf
        _, ffprobe = _sf.get_or_fetch_platform_executables_else_raise()
        return str(ffprobe)
    except Exception:
        return "ffprobe"


def run_ffmpeg(args: Sequence[str], ffmpeg_binary: str = _SENTINEL) -> subprocess.CompletedProcess:
    """Run ffmpeg with the given argument list.

    The first element of `args` must NOT be "ffmpeg" — it is prepended here.
    Raises RuntimeError with the last 1000 chars of stderr on non-zero exit.
    """
    binary = _resolve(ffmpeg_binary)
    cmd = [binary, *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg failed (exit {result.returncode}):\n"
            f"cmd: {' '.join(cmd[:6])}…\n"
            f"stderr: {result.stderr[-1000:]}"
        )
    return result


def run_ffprobe(args: Sequence[str], ffmpeg_binary: str = _SENTINEL) -> subprocess.CompletedProcess:
    """Run ffprobe using the binary that matches the resolved ffmpeg."""
    binary = _resolve_ffprobe(ffmpeg_binary)
    cmd = [binary, *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed (exit {result.returncode}):\n"
            f"stderr: {result.stderr[-500:]}"
        )
    return result


def get_video_info(path: Path, ffmpeg_binary: str = _SENTINEL) -> dict:
    """Return width, height (pixels) of the first video stream via ffprobe."""
    import json
    result = run_ffprobe(
        [
            "-v", "quiet",
            "-print_format", "json",
            "-show_streams",
            "-select_streams", "v:0",
            str(path),
        ],
        ffmpeg_binary=ffmpeg_binary,
    )
    stream = json.loads(result.stdout)["streams"][0]
    return {"width": int(stream["width"]), "height": int(stream["height"])}


def check_filter(filter_name: str, ffmpeg_binary: str = _SENTINEL) -> bool:
    """Return True if the given ffmpeg filter is available in this build."""
    binary = _resolve(ffmpeg_binary)
    result = subprocess.run([binary, "-filters"], capture_output=True, text=True)
    return filter_name in result.stdout
