"""Stage 7 — generate platform-tailored post copy via Claude.

One API call per clip produces titles, descriptions, and hashtags for all
platforms simultaneously.  Results are cached to data/work/{slug}_metadata.json
so re-running distribute never re-charges the API.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from clipforge.config import Settings
from clipforge.models import ClipCandidate, ClipMetadata, Platform, Transcript

log = logging.getLogger(__name__)

_SYSTEM = """\
You write social media post copy for short viral video clips.
You are given the verbatim transcript of the clip, the hook line, and why the clip
was selected as viral content.  Your task is to produce post copy for four platforms.

Return ONLY a valid JSON object — no markdown fences, no commentary — with this shape:
{
  "tiktok":   {"title": "...", "description": "...", "hashtags": ["word", ...]},
  "reels":    {"title": "...", "description": "...", "hashtags": ["word", ...]},
  "shorts":   {"title": "...", "description": "...", "hashtags": ["word", ...]},
  "facebook": {"title": "...", "description": "...", "hashtags": ["word", ...]}
}

Rules that must not be broken:
- title: max 100 characters. Be clickbaity ONLY if the content genuinely supports it.
  The title must accurately represent what is actually said or shown — never mislead.
- description: 1–3 sentences. Match the platform's tone (see below).
  TikTok/Reels: punchy, first-person or direct-address, optional call-to-action.
  YouTube Shorts: include a keyword or two for SEO; factual opener.
  Facebook: conversational, slightly longer is fine.
- hashtags: strings WITHOUT the # sign, all lowercase.
  TikTok: 5–8 tags mixing niche + broad trending.
  Reels: 6–10 tags, mix topic + creator tags.
  Shorts: 3–5 tags, SEO-focused.
  Facebook: 3–5 tags, broad.
- No emojis unless they add clear value.
"""


def _clip_text(transcript: Transcript, candidate: ClipCandidate) -> str:
    return " ".join(
        w.text for w in transcript.words
        if candidate.start_s <= w.start < candidate.end_s
    ).strip()


def generate_metadata(
    candidate: ClipCandidate,
    transcript: Transcript,
    settings: Settings,
) -> list[ClipMetadata]:
    """Stage 7 — generate platform-tailored titles, descriptions, and hashtags.

    Returns one ClipMetadata per platform in settings.default_platforms.
    Results are cached to data/work/{slug}_metadata.json.
    """
    import anthropic

    slug = f"{candidate.source_id}_{candidate.start_s:.0f}_{candidate.end_s:.0f}"
    cache_path = settings.work_dir / f"{slug}_metadata.json"

    if cache_path.exists():
        log.info("  metadata cache hit: %s", cache_path.name)
        raw_cache = json.loads(cache_path.read_text())
        return [
            ClipMetadata(platform=Platform(k), **v)
            for k, v in raw_cache.items()
            if Platform(k) in settings.default_platforms
        ]

    clip_transcript = _clip_text(transcript, candidate)
    if not clip_transcript:
        log.warning("No transcript text for %s — skipping metadata", slug)
        return []

    user_msg = (
        f"CLIP TRANSCRIPT:\n{clip_transcript}\n\n"
        f"HOOK: {candidate.hook}\n"
        f"WHY VIRAL: {candidate.why_viral}\n"
        f"TITLE IDEA: {candidate.title_idea or 'none'}\n\n"
        "Produce the JSON post copy for all four platforms."
    )

    log.info("  calling Claude for metadata: %s", slug)
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    response = client.messages.create(
        model=settings.llm_model,
        max_tokens=1024,
        system=_SYSTEM,
        messages=[{"role": "user", "content": user_msg}],
    )

    # Find the text block (defensive: some responses have multiple content blocks)
    text_block = next((b for b in response.content if hasattr(b, "text")), None)
    raw = text_block.text.strip() if text_block else ""
    log.debug("  raw response (%d chars): %s", len(raw), raw[:120])

    # Extract JSON object from the response — handles markdown fences and any preamble
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        raise ValueError(
            f"No JSON object in Claude response for {slug} "
            f"(stop={response.stop_reason}, len={len(raw)}): {raw[:200]!r}"
        )
    data: dict = json.loads(m.group())

    # Cache the raw response so we never re-call the API for this clip
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))

    results: list[ClipMetadata] = []
    for platform in settings.default_platforms:
        platform_data = data.get(platform.value)
        if not platform_data:
            log.warning("  no metadata returned for platform %s", platform.value)
            continue
        meta = ClipMetadata(platform=platform, **platform_data)
        results.append(meta)
        log.info("  [%s] %s", platform.value, meta.title)

    return results
