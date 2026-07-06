from __future__ import annotations

import json
import logging

from clipforge.config import Settings
from clipforge.models import ClipCandidate, SourceVideo, Transcript, Word

log = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are an expert short-form content producer. You analyse transcripts of long videos and \
identify the best 30–60 second windows to clip for TikTok, Instagram Reels, YouTube Shorts, \
and Facebook Reels.

A great clip:
- Opens with a strong hook in the first 1–2 seconds (shocking stat, bold claim, relatable \
pain point, or curiosity gap — something that makes a viewer stop scrolling instantly)
- Tells a complete mini-story or makes a single clear point without needing outside context
- Ends cleanly on a sentence boundary — never mid-sentence
- Has high emotional resonance: funny, inspiring, surprising, relatable, or thought-provoking
- Works as a standalone piece — a viewer who has never seen the original video understands it

Avoid clips that:
- Start mid-thought or require context from earlier in the video
- Tail off without a clear conclusion
- Are purely introductory filler ("today we're going to talk about...")
"""

_FRESH_SYSTEM_PROMPT = """\
You are an expert short-form content producer specialising in viral short-form video. \
You analyse long-video transcripts and find fresh clip candidates that have NOT yet been used.

A great clip:
- Opens with a strong hook in the first 1–2 seconds that makes a viewer stop scrolling
- Tells a complete mini-story or makes a single clear point without requiring outside context
- Ends on a clean sentence boundary — never mid-sentence
- Works as a fully standalone piece

For this request you are looking for VARIETY. The caller already has clips on one theme. \
Your job is to find moments with a DIFFERENT emotional character. Consider all of these angles:
- Funny / absurd / unexpected — something that makes people laugh or say "wait, what?"
- Surprising fact or counterintuitive insight — makes people think "I never knew that"
- Heartwarming / wholesome — feel-good moment viewers share with family
- Tense / dramatic — a high-stakes admission, confrontation, or reveal
- Controversial or strongly opinionated — something that will spark debate in the comments
- Practical tip or life-lesson — "save this" educational moment
- Shocking or jaw-dropping — statistic, story, or outcome that stops the scroll cold

Pick whichever angles best fit what is ACTUALLY IN THE TRANSCRIPT. Do not force an angle \
that isn't there. Aim for emotional variety across your selections.

Avoid clips that:
- Overlap with the already-selected windows listed in the prompt
- Start mid-thought or require context from earlier
- Tail off without a clear conclusion
- Are purely introductory filler
"""


def _fmt_time(seconds: float) -> str:
    m = int(seconds) // 60
    s = int(seconds) % 60
    return f"{m:02d}:{s:02d}"


def _format_transcript(transcript: Transcript, block_seconds: float = 30.0) -> str:
    """Group words into time-stamped blocks for LLM consumption.

    Output format:
        [MM:SS] word word word word…
        [MM:SS] word word word word…

    One block per `block_seconds` of audio. Keeps the total token count
    predictable while giving the LLM enough temporal resolution to pick
    accurate clip boundaries.
    """
    if not transcript.words:
        return ""

    blocks: list[str] = []
    block_words: list[str] = []
    block_start = transcript.words[0].start
    block_cutoff = block_start + block_seconds

    for word in transcript.words:
        if word.start >= block_cutoff and block_words:
            blocks.append(f"[{_fmt_time(block_start)}] {' '.join(block_words)}")
            block_words = []
            block_start = word.start
            block_cutoff = block_start + block_seconds
        block_words.append(word.text)

    if block_words:
        blocks.append(f"[{_fmt_time(block_start)}] {' '.join(block_words)}")

    return "\n".join(blocks)


def _build_user_prompt(
    formatted_transcript: str,
    video: SourceVideo,
    settings: Settings,
    excluded: list[ClipCandidate] | None = None,
) -> str:
    duration_min = (video.duration_s or 0) / 60

    exclusion_block = ""
    if excluded:
        lines = "\n".join(
            f"  {c.start_s:.0f}s–{c.end_s:.0f}s  \"{c.hook}\""
            for c in excluded
        )
        exclusion_block = (
            f"\nALREADY SELECTED — do NOT return clips that overlap these windows:\n"
            f"{lines}\n"
        )

    return f"""\
Transcript of a {duration_min:.0f}-minute video. Timestamps are in [MM:SS] format; \
each line covers approximately 30 seconds of audio.
{exclusion_block}
<transcript>
{formatted_transcript}
</transcript>

Select the 5–8 strongest clip candidates. Each clip must be between \
{settings.clip_min_s} and {settings.clip_max_s} seconds long.

Return ONLY a JSON array — no markdown fences, no explanation. Schema:
[
  {{
    "start_s": <float — start time in seconds>,
    "end_s":   <float — end time in seconds>,
    "hook":    "<exact words the viewer hears in the first 2 seconds of the clip>",
    "why_viral": "<one sentence: why this moment will stop a scrolling thumb>",
    "score":   <float 0.0–1.0, virality confidence>,
    "title_idea": "<short punchy title, max 60 chars>"
  }}
]

Sort by score descending. Ensure start_s and end_s land on sentence boundaries."""


def _parse_candidates(raw: str, video: SourceVideo, settings: Settings) -> list[ClipCandidate]:
    """Parse LLM JSON output into validated ClipCandidate objects."""
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"LLM returned invalid JSON: {exc}\n\nRaw response:\n{raw[:500]}") from exc

    if not isinstance(items, list):
        raise ValueError(f"Expected a JSON array, got {type(items).__name__}")

    video_duration = video.duration_s or float("inf")
    candidates: list[ClipCandidate] = []
    for item in items:
        duration = item["end_s"] - item["start_s"]
        if not (settings.clip_min_s <= duration <= settings.clip_max_s):
            log.warning(
                "Skipping candidate at %.1fs–%.1fs: duration %.1fs outside [%d, %d]",
                item["start_s"], item["end_s"], duration,
                settings.clip_min_s, settings.clip_max_s,
            )
            continue
        if item["start_s"] >= video_duration:
            log.warning(
                "Skipping candidate at %.1fs–%.1fs: start_s exceeds video duration %.1fs",
                item["start_s"], item["end_s"], video_duration,
            )
            continue
        candidates.append(
            ClipCandidate(
                source_id=video.source_id,
                start_s=item["start_s"],
                end_s=item["end_s"],
                hook=item["hook"],
                why_viral=item["why_viral"],
                score=float(item["score"]),
                title_idea=item.get("title_idea"),
            )
        )

    return sorted(candidates, key=lambda c: c.score, reverse=True)


def select(
    transcript: Transcript,
    video: SourceVideo,
    settings: Settings,
    excluded: list[ClipCandidate] | None = None,
) -> list[ClipCandidate]:
    """Stage 3 — use Claude to score and select the best clip windows.

    Formats the word-level transcript into 30-second timestamped blocks,
    sends it to the configured LLM, and returns a ranked list of
    ClipCandidates within [clip_min_s, clip_max_s].

    Pass `excluded` to get a fresh batch that avoids already-selected windows
    and actively seeks different emotional angles.
    """
    if not settings.anthropic_api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")

    import anthropic

    fresh_mode = bool(excluded)
    system_prompt = _FRESH_SYSTEM_PROMPT if fresh_mode else _SYSTEM_PROMPT

    formatted   = _format_transcript(transcript)
    user_prompt = _build_user_prompt(formatted, video, settings, excluded=excluded)

    log.info(
        "Sending transcript to %s (%d words, %d blocks)%s…",
        settings.llm_model,
        len(transcript.words),
        formatted.count("\n") + 1,
        "  [FRESH — avoiding %d existing clips]" % len(excluded) if fresh_mode else "",
    )

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    message = client.messages.create(
        model=settings.llm_model,
        max_tokens=2048,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    raw = message.content[0].text.strip()
    # Strip markdown fences if present
    m = __import__("re").search(r"\[.*\]", raw, __import__("re").DOTALL)
    if m:
        raw = m.group()
    log.debug("LLM raw response:\n%s", raw)

    candidates = _parse_candidates(raw, video, settings)
    log.info("Selected %d clip candidates", len(candidates))
    for c in candidates:
        log.info(
            "  [%.2f] %.0fs–%.0fs (%.0fs)  hook: %s",
            c.score, c.start_s, c.end_s, c.end_s - c.start_s, c.hook[:60],
        )

    return candidates
