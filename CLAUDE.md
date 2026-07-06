# ClipForge

Automated pipeline: authorized long-form video → short vertical 9:16 clips with captions, ready to post on TikTok, Instagram Reels, YouTube Shorts, and Facebook Reels.

## Pipeline stages

| # | Module | CLI command | What it does |
|---|--------|-------------|--------------|
| 1 | `ingest.py` | `clipforge ingest` | Resolve source path → `SourceVideo` (sha1 ID, duration) |
| 2 | `transcribe.py` | `clipforge transcribe` | Groq Whisper → word-level `Transcript` with timestamps |
| 3 | `select.py` | `clipforge select` | Claude picks 5–8 viral `ClipCandidate`s from transcript |
| 4 | `reframe.py` | `clipforge reframe` | Two-pass face tracking → dynamic 9:16 crop |
| 5 | `caption.py` | `clipforge caption` | Karaoke ASS captions burned via libass |
| 6 | `render.py` | `clipforge render` | Platform-specific H.264 re-encode |
| 7+8 | `metadata.py` + `distribute.py` | `clipforge distribute` | Claude writes post copy; bundles assembled |
| 9 | `track.py` | — | **Not yet implemented** — SQLite views/earnings tracking |

Every stage caches its output. Re-running a stage is safe and free (skips if output exists).

## Data directories

```
data/inbox/           ← drop source videos here
data/work/            ← all intermediate artifacts (safe to delete to re-run)
data/out/             ← final platform renders
data/out/bundles/     ← posting-ready folders, one per clip
```

Work-dir naming for a video with `source_id = abc123`:
```
abc123_transcript.json
abc123_candidates.json
abc123_candidates_fresh.json   ← from --fresh run
abc123_{start}_{end}_reframed.mp4
abc123_{start}_{end}_captioned.mp4
abc123_{start}_{end}_metadata.json
```

## Core models (`models.py`)

```
SourceVideo       path, source_id (12-char sha1), duration_s
Transcript        list[Word(text, start, end)], full text, language
ClipCandidate     source_id, start_s, end_s, hook, why_viral, score, title_idea
RenderedClip      path, candidate, platform, width, height, duration_s
ClipMetadata      title, description, hashtags[], platform
ClipBundle        video: RenderedClip, metadata: list[ClipMetadata]
Platform          StrEnum — tiktok | reels | shorts | facebook
```

## Tech stack

| Layer | Library | Notes |
|-------|---------|-------|
| CLI | typer | Subcommand per stage |
| Config | pydantic-settings | `.env` → `Settings`; all paths/keys live here |
| Models | pydantic v2 | Strict, JSON-serialisable |
| Transcription | groq (`whisper-large-v3-turbo`) | Word timestamps, `language=None` = auto-detect |
| LLM | anthropic SDK | `claude-sonnet-4-6` for select + metadata |
| Video | static-ffmpeg | Bundled binary — no system ffmpeg needed |
| Face detection | opencv-python | Haar cascades (frontal face + eye refinement) |
| Dependency mgmt | uv | `pyproject.toml`, `.venv` |

## Face tracking (`face.py`)

Two-pass strategy that gives sub-frame precision on scene cuts:

**Pass 1 — scene detection at 10fps** (480px frames, histogram Bhattacharyya distance ≥ 0.12 = cut). Gives ±0.1s cut timing.

**Pass 2 — face detection at 2fps** (Haar cascade, half-res frames). Finds speaker position.

**Merge** — each 2fps sample is tagged with the nearest 10fps cut time if one fell in its window. Snap keyframe is placed at that precise cut time, not the coarser 2fps boundary.

**Adaptive smoothing:**
- Jump 15–40% of frame width without SC → discard as false detection
- Jump >40% or SC present → instant snap keyframe
- Otherwise → EWMA drift (α=0.3), max 1 smooth KF/second, min 40px delta

## Captions (`caption.py`)

- ASS format, `\k` karaoke tags (current word = yellow, upcoming = white)
- Impact font, 82pt, bottom-center: Alignment=2, MarginV=210
- Explicit `\N` line breaks every 3 words — prevents libass auto-wrap from reversing reading order
- UTF-8 encoding throughout (Polish and other Latin Extended-A characters work)

## Platform specs (`render.py`)

All: 1080×1920, H.264, 30fps, `-movflags +faststart`
- TikTok / Reels / Facebook: CRF 23, 128k AAC
- YouTube Shorts: CRF 21, 192k AAC (higher quality to survive YT re-compression)

## Critical constraints

**Modularity** — every stage must be independently callable with `(input_model, settings)`. No globals, no side-channel state. This is non-negotiable because the SaaS migration wraps each stage as a Celery task.

**ffmpeg calls** — always use `run_ffmpeg()` / `run_ffprobe()` from `clipforge.ffmpeg`, never `subprocess.run(["ffmpeg", ...])` directly. This ensures the static binary is resolved consistently.

**Settings injection** — pass `Settings` into functions; never instantiate at module level or import inside a stage function body (except lazily inside the function scope, as done in `cli.py`).

**Commas in ffmpeg expressions** — filter option values must escape commas as `\,` or ffmpeg parses them as filter separators. See `build_crop_x_expr` for the established pattern.

**Caching pattern** — every stage checks `if out_path.exists(): return out_path` before doing any work. Use `--force` flags in the CLI to invalidate.

## Development workflow

```bash
# Environment
source .venv/bin/activate          # or: uv run clipforge …

# Typical run order for a new video
clipforge transcribe myvideo.mp4
clipforge select myvideo.mp4
clipforge reframe myvideo.mp4
clipforge caption myvideo.mp4
clipforge render myvideo.mp4
clipforge distribute myvideo.mp4

# Get a second batch of clips with different emotional angles
clipforge select myvideo.mp4 --fresh

# Re-render after changing captions (clears render cache)
clipforge render myvideo.mp4 --force

# Tests
uv run pytest
```

## Environment variables (`.env`)

```
ANTHROPIC_API_KEY=sk-ant-...
GROQ_API_KEY=gsk_...
LLM_MODEL=claude-sonnet-4-6
TRANSCRIBE_BACKEND=groq
FFMPEG_BINARY=ffmpeg        # leave as default to use static-ffmpeg
CAPTION_FONT=Impact
CLIP_MIN_S=30
CLIP_MAX_S=60
DEFAULT_PLATFORMS=tiktok,reels,shorts,facebook
```

## Bundle output format

```
data/out/bundles/01_Clip_Title_Here/
  tiktok.mp4
  reels.mp4
  shorts.mp4
  facebook.mp4
  post_tiktok.txt       ← title + description + attribution + @handle + #hashtags
  post_reels.txt
  post_shorts.txt
  post_facebook.txt
```

Post text structure:
```
{title}

{description}

{campaign attribution line}

{platform @handle}          ← omitted for Facebook

#RequiredTag1 #RequiredTag2 #topic1 #topic2 …
```

## SaaS migration (planned)

Target stack: FastAPI + Celery + Redis (Railway) · Supabase (Postgres + Auth + Storage) · Next.js (Vercel) · Stripe

The pipeline code barely changes — stages become thin Celery task wrappers, local file paths swap for Supabase Storage URLs. Phases:
1. Docker + cloud storage + job queue
2. Auth + REST API
3. Next.js frontend
4. Stripe billing
5. Hardening + launch

## Known gaps / not yet implemented

- `track.py` (Stage 9) — raises `NotImplementedError`
- `orchestrator.py` — full `run_pipeline()` will fail at Stage 9; use per-stage CLI commands instead
- Polish / multilingual metadata — post copy defaults to English; needs `content_language` config to override
- No tests for pipeline stages (only scaffold exists)
