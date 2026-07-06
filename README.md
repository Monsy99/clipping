# clipforge

Automated pipeline that turns one long authorized source video into multiple short vertical clips
with burned-in captions, ready to post on TikTok, Instagram Reels, YouTube Shorts, and Facebook Reels.

## Pipeline stages

```
ingest → transcribe → select → reframe → caption → render → metadata → distribute → track
```

| # | Stage | What it does |
|---|-------|-------------|
| 1 | **ingest** | Resolves a source ref (path / URL / campaign file) into a local `SourceVideo` |
| 2 | **transcribe** | Word-level transcript via Groq / OpenAI Whisper or local WhisperX |
| 3 | **select** | LLM scores windows and returns ranked `ClipCandidate` list |
| 4 | **reframe** | Crops each candidate window to 9:16 vertical |
| 5 | **caption** | Burns word-level captions into the reframed clip |
| 6 | **render** | Encodes per-platform specs (TikTok, Reels, Shorts, Facebook) |
| 7 | **metadata** | LLM generates platform-tailored titles, descriptions, hashtags |
| 8 | **distribute** | Assembles `ClipBundle` (video + cover + metadata) |
| 9 | **track** | Persists `PostRecord` rows to SQLite |

## Quick start

```bash
# 1. Install uv (if not already installed)
curl -LsSf https://astral.sh/uv/install.sh | sh && source $HOME/.local/bin/env

# 2. Install dependencies
uv sync

# 3. Configure secrets
cp .env.example .env
# Edit .env and fill in at minimum ANTHROPIC_API_KEY + GROQ_API_KEY

# 4. Drop an authorized source video into data/inbox/
cp /path/to/your/video.mp4 data/inbox/

# 5. Run
uv run clipforge run data/inbox/video.mp4
```

## CLI reference

```bash
uv run clipforge --help             # all commands
uv run clipforge version            # print version
uv run clipforge run <source_ref>   # full pipeline
uv run clipforge ingest <source>    # run stage 1 in isolation
uv run clipforge transcribe <path>  # run stage 2 in isolation
uv run clipforge select <path>      # run stage 3 in isolation
uv run clipforge reframe <path>     # run stage 4 in isolation
uv run clipforge caption <path>     # run stage 5 in isolation
uv run clipforge render <path>      # run stage 6 in isolation
uv run clipforge metadata <hook>    # run stage 7 in isolation
```

## Development

```bash
uv run pytest          # run smoke tests
uv run pytest -v       # verbose
```

## Configuration

All settings live in `.env` (see `.env.example` for every key). They are also
overridable with environment variables — useful in CI or Docker.

Key settings:

| Variable | Default | Notes |
|----------|---------|-------|
| `ANTHROPIC_API_KEY` | — | Required for `select` + `metadata` stages |
| `TRANSCRIBE_BACKEND` | `groq` | `groq` \| `openai` \| `whisperx_local` |
| `GROQ_API_KEY` | — | Required when backend is `groq` |
| `OPENAI_API_KEY` | — | Required when backend is `openai` |
| `LLM_MODEL` | `claude-sonnet-4-6` | Any Claude model id |
| `CLIP_MIN_S` | `30` | Minimum clip length in seconds |
| `CLIP_MAX_S` | `60` | Maximum clip length in seconds |
| `DEFAULT_PLATFORMS` | all four | Comma-separated: `tiktok,reels,shorts,facebook` |

## Project layout

```
src/clipforge/
  config.py            # Settings (pydantic-settings)
  models.py            # All pydantic data models
  cli.py               # typer CLI
  pipeline/
    orchestrator.py    # run_pipeline() — chains all stages
    ingest.py          # Stage 1
    transcribe.py      # Stage 2
    select.py          # Stage 3
    reframe.py         # Stage 4
    caption.py         # Stage 5
    render.py          # Stage 6
    metadata.py        # Stage 7
    distribute.py      # Stage 8
    track.py           # Stage 9
data/
  inbox/               # Drop authorized source videos here
  work/                # Intermediate artifacts (auto-generated)
  out/                 # Final clip bundles (auto-generated)
tests/
  test_scaffold.py     # Smoke tests
```
