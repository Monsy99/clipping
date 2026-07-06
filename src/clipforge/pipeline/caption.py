from __future__ import annotations

import logging
from pathlib import Path

from clipforge.config import Settings
from clipforge.ffmpeg import run_ffmpeg
from clipforge.models import ClipCandidate, Transcript, Word

log = logging.getLogger(__name__)

_MAX_WORDS = 5       # words per phrase (grouping boundary)
_WORDS_PER_LINE = 3  # words per visual line within a phrase
_PAUSE_BREAK = 0.6   # seconds gap that forces a new phrase


def _clip_words(transcript: Transcript, candidate: ClipCandidate) -> list[Word]:
    """Extract words within the clip window with timestamps relative to clip start."""
    offset = candidate.start_s
    return [
        Word(text=w.text, start=w.start - offset, end=w.end - offset)
        for w in transcript.words
        if candidate.start_s <= w.start < candidate.end_s
    ]


def _group(words: list[Word]) -> list[list[Word]]:
    """Split words into caption phrases on pauses or max-word-count boundaries."""
    if not words:
        return []
    groups: list[list[Word]] = []
    current: list[Word] = [words[0]]
    for i in range(1, len(words)):
        gap = words[i].start - words[i - 1].end
        if gap > _PAUSE_BREAK or len(current) >= _MAX_WORDS:
            groups.append(current)
            current = []
        current.append(words[i])
    if current:
        groups.append(current)
    return groups


def _ts(seconds: float) -> str:
    """Format seconds as an ASS timestamp: H:MM:SS.cs"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s_full = seconds % 60
    s_int = int(s_full)
    cs = round((s_full - s_int) * 100)
    return f"{h}:{m:02d}:{s_int:02d}.{cs:02d}"


def _build_ass(groups: list[list[Word]], font: str = "Impact") -> str:
    """Generate an ASS subtitle file with karaoke word highlighting.

    ASS colours are &HAABBGGRR (alpha, blue, green, red channels).
    Primary   = yellow — the word being spoken right now.
    Secondary = white  — words in the phrase that haven't been reached yet.
    """
    yellow = "&H0000FFFF"   # R=FF G=FF B=00 → yellow
    white  = "&H00FFFFFF"
    black  = "&H00000000"
    transp = "&HFF000000"   # fully transparent background

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},82,"
        f"{yellow},{white},{black},{transp},"
        f"-1,0,0,0,100,100,0,0,1,5,3,2,50,50,210,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines: list[str] = []
    for group in groups:
        if not group:
            continue
        start = group[0].start
        end = group[-1].end

        # \k<centiseconds> switches each word from Secondary → Primary colour.
        # Split into visual lines of ≤ _WORDS_PER_LINE words with explicit \N breaks.
        # Without this, libass auto-wrap with bottom-anchor (Alignment=2) puts the
        # overflow line above the first line, reversing reading order.
        parts: list[str] = []
        for w in group:
            duration_cs = max(1, round((w.end - w.start) * 100))
            parts.append(f"{{\\k{duration_cs}}}{w.text.upper()}")
        visual_lines = [
            " ".join(parts[i : i + _WORDS_PER_LINE])
            for i in range(0, len(parts), _WORDS_PER_LINE)
        ]
        karaoke_text = "\\N".join(visual_lines)

        lines.append(
            f"Dialogue: 0,{_ts(start)},{_ts(end)},Default,,0,0,0,,{karaoke_text}"
        )

    return header + "\n".join(lines) + "\n"


def caption(
    reframed: Path,
    transcript: Transcript,
    candidate: ClipCandidate,
    settings: Settings,
) -> Path:
    """Stage 5 — burn word-synced captions into the reframed clip.

    Writes an ASS subtitle file with karaoke \\k tags (one per word), then
    burns it via ffmpeg's libass subtitles filter. The current word lights up
    yellow; upcoming words are white. Requires ffmpeg built with --enable-libass.

    On macOS dev: point FFMPEG_BINARY in .env to a static ffmpeg with libass.
    On cloud/Docker: apt-get install ffmpeg (Ubuntu's package includes libass).
    """
    slug = f"{candidate.source_id}_{candidate.start_s:.0f}_{candidate.end_s:.0f}"
    out_path = settings.work_dir / f"{slug}_captioned.mp4"

    if out_path.exists():
        log.info("  caption cache hit: %s", out_path.name)
        return out_path

    words = _clip_words(transcript, candidate)
    if not words:
        log.warning(
            "No words in window %.0f–%.0fs; returning reframed without captions",
            candidate.start_s, candidate.end_s,
        )
        return reframed

    groups = _group(words)
    ass_content = _build_ass(groups, font=settings.caption_font)

    settings.work_dir.mkdir(parents=True, exist_ok=True)

    log.info(
        "Burning captions: %d words → %d phrases → %s",
        len(words), len(groups), out_path.name,
    )

    ass_path = settings.work_dir / f"{slug}.ass"
    ass_path.write_text(ass_content, encoding="utf-8")

    try:
        # Use absolute path — relative paths confuse ffmpeg's filtergraph parser.
        abs_ass = str(ass_path.resolve())

        run_ffmpeg(
            [
                "-y",
                "-i", str(reframed),
                "-vf", f"subtitles={abs_ass}",
                "-c:v", "libx264",
                "-crf", "18",
                "-preset", "fast",
                "-c:a", "copy",
                str(out_path),
            ],
            ffmpeg_binary=settings.ffmpeg_binary,
        )
    except Exception:
        ass_path.unlink(missing_ok=True)
        raise

    log.info("  → %s (%.1f MB)", out_path.name, out_path.stat().st_size / 1_048_576)
    return out_path
