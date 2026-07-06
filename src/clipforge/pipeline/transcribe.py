from __future__ import annotations

import logging
import subprocess

from clipforge.ffmpeg import run_ffmpeg
import tempfile
from pathlib import Path

from clipforge.config import Settings
from clipforge.models import SourceVideo, Transcript, Word

log = logging.getLogger(__name__)

# Groq Whisper API limit is 25 MB per request.
# We extract audio at ~40 kbps mono (tiny file) and chunk by duration.
_CHUNK_SECONDS = 600   # 10-minute chunks — well under the size limit at 40 kbps


def _extract_audio_chunk(
    video_path: Path,
    start: float,
    duration: float,
    out: Path,
    ffmpeg_binary: str = "ffmpeg",
) -> None:
    """Extract a mono 16 kHz audio chunk from the video using ffmpeg."""
    run_ffmpeg(
        [
            "-y",
            "-ss", str(start),
            "-i", str(video_path),
            "-t", str(duration),
            "-ac", "1",           # mono
            "-ar", "16000",       # 16 kHz — Whisper's native rate
            "-b:a", "40k",        # low bitrate to stay under 25 MB limit
            str(out),
        ],
        ffmpeg_binary=ffmpeg_binary,
    )


def _transcribe_chunk_groq(audio_path: Path, api_key: str, language: str | None) -> list[Word]:
    """Send one audio chunk to Groq Whisper and return Words with adjusted timestamps."""
    from groq import Groq

    client = Groq(api_key=api_key)

    with open(audio_path, "rb") as f:
        response = client.audio.transcriptions.create(
            file=(audio_path.name, f),
            model="whisper-large-v3-turbo",
            response_format="verbose_json",
            timestamp_granularities=["word"],
            language=language,
        )

    words: list[Word] = []
    for w in response.words or []:
        # Groq returns words as dicts or objects depending on SDK version
        if isinstance(w, dict):
            words.append(Word(text=w["word"], start=w["start"], end=w["end"]))
        else:
            words.append(Word(text=w.word, start=w.start, end=w.end))
    return words


def _transcribe_groq(video: SourceVideo, settings: Settings) -> Transcript:
    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Add it to your .env file."
        )

    duration = video.duration_s or 0.0
    if duration == 0.0:
        # Unknown duration — treat whole file as one chunk
        duration = _CHUNK_SECONDS

    all_words: list[Word] = []
    chunk_starts = list(range(0, int(duration), _CHUNK_SECONDS))
    total_chunks = len(chunk_starts)
    detected_language: str | None = None

    with tempfile.TemporaryDirectory(prefix="clipforge_transcribe_") as tmp:
        tmp_dir = Path(tmp)

        for i, start in enumerate(chunk_starts):
            chunk_duration = min(_CHUNK_SECONDS, duration - start)
            chunk_path = tmp_dir / f"chunk_{i:04d}.mp3"

            log.info(
                "Transcribing chunk %d/%d  (%.0fs – %.0fs)…",
                i + 1, total_chunks, start, start + chunk_duration,
            )

            _extract_audio_chunk(video.path, start, chunk_duration, chunk_path, settings.ffmpeg_binary)

            chunk_words = _transcribe_chunk_groq(
                chunk_path, settings.groq_api_key, language=None
            )

            # Shift word timestamps by the chunk's start offset
            for w in chunk_words:
                all_words.append(Word(text=w.text, start=w.start + start, end=w.end + start))

    full_text = " ".join(w.text for w in all_words)
    log.info("Transcription complete: %d words, language=%s", len(all_words), detected_language)

    return Transcript(words=all_words, text=full_text, language=detected_language)


def transcribe(video: SourceVideo, settings: Settings) -> Transcript:
    """Stage 2 — produce a word-level Transcript from a SourceVideo.

    Dispatches to the backend chosen by settings.transcribe_backend:
      - "groq"          : Groq Whisper API (whisper-large-v3-turbo)
      - "openai"        : OpenAI Whisper API  [not yet implemented]
      - "whisperx_local": local WhisperX      [not yet implemented]

    Large files are automatically split into 10-minute chunks to stay
    within the Groq 25 MB per-request limit.
    """
    backend = settings.transcribe_backend.lower()

    if backend == "groq":
        return _transcribe_groq(video, settings)

    raise NotImplementedError(
        f"transcribe: backend '{backend}' not yet implemented. "
        "Set TRANSCRIBE_BACKEND=groq in your .env."
    )
