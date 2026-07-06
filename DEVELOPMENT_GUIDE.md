# ClipForge — Development Guide

> A living document. Update the **Implementation Log** and **Stage Status** table after each build iteration so this guide always reflects the true state of the project.

---

## What this project is (plain English)

You have a long video — a podcast, interview, lecture, or brand content — that you're authorized to use. ClipForge automatically:

1. **Downloads or accepts** the video file.
2. **Transcribes** every word with timestamps — like a super-accurate subtitle file.
3. **Finds the best moments** using an AI (Claude) that reads the transcript and picks the 30–60 second windows most likely to go viral.
4. **Crops the video** from widescreen (16:9, like a YouTube video) to vertical (9:16, like a TikTok) while keeping the speaker in frame.
5. **Burns captions** into the video — the animated word-by-word text you see on every short-form clip.
6. **Encodes a copy** per platform (TikTok, Reels, Shorts, Facebook) to the right specs.
7. **Generates titles, descriptions, and hashtags** for each clip using the AI.
8. **Bundles** each clip into a ready-to-post folder with everything you need.
9. **Logs** every post, its views, and earnings to a local database.

The end result: you drop one authorized source video in, the pipeline runs, and you get back 3–8 short clips ready to post — or ready to hand to a scheduler.

---

## Pipeline at a glance

```
ingest → transcribe → select → reframe → caption → render → metadata → distribute → track
  1           2          3        4          5         6         7           8           9
```

| # | Stage | Input | Output | Status |
|---|-------|-------|--------|--------|
| 1 | **ingest** | path / URL / campaign file | `SourceVideo` | 🟢 Complete |
| 2 | **transcribe** | `SourceVideo` | `Transcript` (words + timestamps) | 🟢 Complete |
| 3 | **select** | `Transcript` + `SourceVideo` | `list[ClipCandidate]` | 🟢 Complete |
| 4 | **reframe** | `SourceVideo` + `ClipCandidate` | `Path` (9:16 clip) | 🟢 Complete |
| 5 | **caption** | reframed `Path` + `Transcript` | `Path` (captioned clip) | 🟡 Pass-through |
| 6 | **render** | captioned `Path` + platform | `RenderedClip` | 🟢 Complete |
| 7 | **metadata** | `ClipCandidate` + `Transcript` | `list[ClipMetadata]` | 🔴 Stub |
| 8 | **distribute** | `list[RenderedClip]` + metadata | `ClipBundle` | 🔴 Stub |
| 9 | **track** | `ClipBundle` | SQLite row | 🔴 Stub |

**Legend:** 🔴 Stub (raises NotImplementedError) · 🟡 Partial · 🟢 Complete

---

## Implementation Log

> Add one entry per build session. Keep the most recent at the top.

### 2026-06-06 — Prompt 03: Reframe + Render
- `reframe` (Stage 4) fully implemented: single ffmpeg pass — input-seek to timestamp, centre-crop `ih*9/16:ih`, scale to 1080×1920, H.264 CRF-18 intermediate at 30fps. Caches to `data/work/`.
- `caption` (Stage 5) implemented as transparent pass-through so the pipeline runs end-to-end. Real caption burning comes in Prompt 04.
- `render` (Stage 6) fully implemented: re-encodes per-platform with `+faststart` for web playback. TikTok/Reels/Facebook at CRF 23; YouTube Shorts at CRF 21 (slightly higher quality). Outputs to `data/out/`.
- 4K source (3840×2160) → 1080×1920 vertical output, ~13–25 MB per rendered clip.
- 19 tests passing.
- Verified: 8 clips × 4 platforms = **32 output files** in `data/out/`. All rendered clean.
- **What's next:** Prompt 04 — implement `caption` (Stage 5): generate word-synced ASS subtitle file from transcript + burn into clip via ffmpeg.

### 2026-06-06 — Prompt 02: Select
- `select` (Stage 3) fully implemented: formats transcript into 30-second timestamped blocks, sends to Claude with a virality-focused system prompt, parses JSON candidates, validates durations, sorts by score.
- `anthropic>=0.40` added to dependencies.
- Candidate caching in `data/work/<source_id>_candidates.json` — re-running the pipeline skips the Claude call.
- 19 tests passing.
- Verified on `WHN_Jordan Matter_Final.mp4`: 8 candidates selected, top hook: *"I have a work dad. I need a home dad."* (score 0.97).
- **What's next:** Prompt 03 — implement `reframe` (Stage 4): cut each clip window from the source, crop to 9:16. Need `ffmpeg` (already installed). Decision needed: face-tracking crop vs. centre-crop for MVP.

### 2026-06-06 — Prompt 01: Ingest + Transcribe
- `ingest` (Stage 1) fully implemented: resolves path/filename, validates extension, extracts duration via ffprobe, returns `SourceVideo` with stable 12-char source ID.
- `transcribe` (Stage 2) fully implemented: extracts mono 16 kHz audio via ffmpeg, chunks into 10-min segments (Groq 25 MB limit), calls Groq `whisper-large-v3-turbo`, stitches word timestamps across chunks.
- Transcript caching in `data/work/<source_id>_transcript.json` — re-running the pipeline skips the Groq call.
- `ffmpeg` and `ffprobe` installed via Homebrew.
- `groq>=0.13` added to dependencies.
- `originals/` added to `.gitignore`.
- 19 tests passing (6 new ingest tests).
- Verified on `WHN_Jordan Matter_Final.mp4` (65.6 min, source ID `e3eecc3fb1d4`).
- **What's next:** Prompt 02 — implement `select` (Stage 3): send transcript to Claude, get back ranked `ClipCandidate` JSON. Need `ANTHROPIC_API_KEY` in `.env`.

### 2026-06-05 — Prompt 00: Scaffold
- Created full project structure: `src/clipforge/`, `data/`, `tests/`.
- Defined all 9 pydantic data models in `models.py`.
- Wired `config.py` (pydantic-settings, loads from `.env`).
- Built `cli.py` with `clipforge run`, per-stage subcommands, and `clipforge version`.
- Built `orchestrator.py` — chains all stages with INFO logging, halts cleanly on the first `NotImplementedError`.
- All 9 stage files exist as typed stubs.
- 13 smoke tests passing.
- `uv` installed and `uv sync` works.
- **What's next:** Prompt 01 — implement `ingest` + `transcribe`. Drop a real authorized video into `data/inbox/` first.

---

## How to run it right now

```bash
# First time only — install uv (if not in PATH yet)
source $HOME/.local/bin/env

# Install / sync dependencies
uv sync

# Copy and fill in your API keys
cp .env.example .env
# Edit .env — at minimum set ANTHROPIC_API_KEY and GROQ_API_KEY

# Check the version (proves it's wired up)
uv run clipforge version

# Run the full pipeline (currently prints a stage trace then stops at Stage 1)
uv run clipforge run data/inbox/your-video.mp4

# Run smoke tests
uv run pytest -v
```

---

## Project file map

```
clipforge/
  pyproject.toml              — deps, project metadata, test config
  .env                        — your secrets (gitignored — NEVER commit)
  .env.example                — template with every key documented
  .gitignore
  README.md                   — quick-start for new contributors
  DEVELOPMENT_GUIDE.md        — this file; update it every iteration

  src/clipforge/
    __init__.py               — version string
    config.py                 — Settings class; all .env vars live here
    logging_setup.py          — configure_logging() called once at startup
    models.py                 — all pydantic data models (the "data contracts")
    cli.py                    — typer CLI: `clipforge run` + per-stage commands
    pipeline/
      orchestrator.py         — run_pipeline(): chains stages 1–9 with logging
      ingest.py               — Stage 1: accept/download source video
      transcribe.py           — Stage 2: word-level transcript
      select.py               — Stage 3: LLM picks best clip windows
      reframe.py              — Stage 4: 16:9 → 9:16 crop
      caption.py              — Stage 5: burn animated captions
      render.py               — Stage 6: encode per platform
      metadata.py             — Stage 7: LLM generates titles/hashtags
      distribute.py           — Stage 8: assemble ready-to-post bundle
      track.py                — Stage 9: SQLite post log

  data/
    inbox/                    — drop authorized source videos here
    work/                     — intermediate files (auto-generated)
    out/                      — final clip bundles (auto-generated)

  tests/
    test_scaffold.py          — smoke tests; add a test file per stage
```

---

## Config reference (`.env` keys)

| Key | Default | Required by |
|-----|---------|-------------|
| `ANTHROPIC_API_KEY` | — | Stages 3, 7 |
| `LLM_MODEL` | `claude-sonnet-4-6` | Stages 3, 7 |
| `TRANSCRIBE_BACKEND` | `groq` | Stage 2 |
| `GROQ_API_KEY` | — | Stage 2 (groq backend) |
| `OPENAI_API_KEY` | — | Stage 2 (openai backend) |
| `REFRAME_BACKEND` | `tool` | Stage 4 |
| `INBOX_DIR` | `./data/inbox` | Stage 1 |
| `WORK_DIR` | `./data/work` | Stages 4–6 |
| `OUT_DIR` | `./data/out` | Stage 6 |
| `CLIP_MIN_S` | `30` | Stage 3 |
| `CLIP_MAX_S` | `60` | Stage 3 |
| `DEFAULT_PLATFORMS` | all four | Stage 6 |

---

## Build order (one Claude Code prompt per stage)

- [x] **Prompt 00** — Scaffold: repo structure, config, models, CLI, stubs, smoke tests ✅
- [x] **Prompt 01** — `ingest` + `transcribe`: accept a local file, call Groq Whisper, get a word-level transcript ✅
- [x] **Prompt 02** — `select`: send transcript to Claude, get back ranked `ClipCandidate` JSON ✅
- [x] **Prompt 03** — `reframe` + `render`: centre-crop to 9:16, encode to all 4 platform formats ✅
- [ ] **Prompt 04** — `caption`: generate ASS subtitle file + burn via ffmpeg.
- [ ] **Prompt 05** — `render`: ffmpeg encode per-platform spec.
- [ ] **Prompt 06** — `metadata`: LLM generates title / description / hashtags per platform.
- [ ] **Prompt 07** — `distribute`: assemble `ClipBundle` (MP4 + cover frame + metadata files).
- [ ] **Prompt 08** — `track`: SQLite schema, insert `PostRecord`, CSV export helper.
- [ ] **Prompt 09** — Polish + QC: quality-check gate, end-to-end batch test on a real video.
- [ ] **Prompt 10+** — Scheduler API integration, multi-account support, auto-posting.

---

## Business strategy

### The three models — only two are legal

| Model | What it is | Legal | Audience needed | Money speed |
|-------|-----------|-------|-----------------|-------------|
| **A. Authorized clipping** | Join campaigns on Whop / Vyro / ClipAffiliates. Clip brand-supplied footage, post to your accounts, get paid per verified view. | ✅ Clean | None required | Fast (days–weeks) |
| **B. Owned niche channel** | Build a channel from footage you own, license, or Creative Commons. | ✅ Clean if rights are real | Yes (slow build) | Slow (months) |
| **C. Repost others' clips** | Scrape trending clips, slap captions on, repost. | ❌ Copyright infringement | — | "Fast" then account death |

**Start with Model A.** It's the legally clean path that pays without needing an audience. Build the pipeline so it also serves Model B later.

**Do not do Model C.** Three copyright strikes deletes the entire YouTube account. One bad week wipes the whole asset.

---

### Legal checklist (read once, then it's simple)

- **Authorized footage only.** Marketplaces exist because the brand uploads footage _for_ clippers. Stay in that lane.
- **Fair use is not a foundation.** Commentary/transformation _can_ support a fair-use defense, but it's a case-by-case legal argument — not a green light for posting dozens of clips a week at scale.
- **Music/audio:** keep the authorized source's embedded audio, or use platform-native sounds added _in-app_. Don't add copyrighted tracks during render.
- **Branded-content disclosure:** if a campaign is promotional, toggle the platform's "paid partnership" disclosure.
- **Tax (you're in the EU):** clipping income is taxable. Track earnings from day one (Stage 9 does this). Handle as self-employment / other income per Polish rules.
- **Bot-like posting** violates ToS even when content is fine. Use official or sanctioned posting routes only.

---

### Accounts to set up before posting

- Dedicated ops email (not your personal one).
- TikTok, YouTube (Shorts), Instagram (Reels), Facebook (Reels).
- Marketplace account — start with **Whop** (no follower minimum, low barrier).
- Password manager + 2FA on everything.

**Account name:** `ClipForge` works across all four platforms — generic enough to clip any campaign, brandable later. Check handle availability simultaneously across platforms before committing.

---

### Costs

| Item | Lean | Pragmatic (ship-fast) |
|------|------|-----------------------|
| Transcription | WhisperX local (free, your GPU) | Groq API (~$0.01–0.02/video) |
| LLM (select + metadata) | Claude API cents per video (~$0.05–0.20) | same |
| Reframe + captions | DIY (free, your time) | Tool sub ~$15–30/mo |
| Distribution | Manual (free) | Unified scheduler ~$30–50/mo |
| **Rough monthly** | **~$5–15** | **~$45–80** |

Start Lean. Upgrade only when Phase 1 earnings justify it.

---

### Quality bar — every clip must clear this before posting

- [ ] **Hook in the first 1–2 seconds** (the LLM should pick windows that _open_ strong).
- [ ] **Speaker stays framed** the whole clip (reframe smoothing must hold).
- [ ] **Captions are word-synced, readable, styled** (large, high-contrast, safe-area aware).
- [ ] **9:16, 1080p, audio embedded.**
- [ ] **Clean cut points** — start/end on sentence boundaries, no mid-word chops.
- [ ] **Title has a curiosity gap or payoff**, not a flat description.

---

### Distribution strategy

- **Cross-post every clip to all four platforms.** Same edit, 3–5× the views.
- **Don't sleep on Facebook Reels** — highest short-form CPM and most clippers ignore it.
- **Volume is the job.** Start at 3–6 posts/day/platform, ramp gradually.
- **Account warming:** new accounts that fire bot-like volume get throttled. Warm gradually, vary captions/covers.
- **Track and double down.** Stage 9's DB tells you which niche/length/hook style earns. Make more of what works.

---

### The honest truth about auto-posting (Stage 8)

Full auto-posting is **not** a Day 1 deliverable:

- **TikTok Content Posting API** needs a manual app audit (days–weeks); posts are private until it passes.
- **YouTube Data API** burns ~1,600 quota units per upload against a default 10,000/day.
- **Instagram/Facebook Reels** via Graph API need Business/Creator account + app review.

**Plan:** Stage 8 outputs a ready-to-post bundle per clip (MP4 + title + description + hashtags + cover frame). Post manually for the first 1–2 weeks, then route through a sanctioned scheduler (Blotato, Postproxy, PostEverywhere) if volume demands it.

---

### Phase roadmap

| Phase | When | Goal | Gate to advance |
|-------|------|------|-----------------|
| **0** | This weekend | Working pipeline + first clips live | Clips clear quality bar; posted manually across all 4 platforms |
| **1** | Weeks 1–4 | Prove the loop as solo operator; first payout | Consistent posting 3–4 weeks + first payout + non-negative $/hour |
| **2** | Months 2–3 | In-source pipeline; near-zero time-per-clip | Pipeline runs near-autonomously; revenue covers tooling several times |
| **3** | Months 3–6 | Convert labor into a business (retainer clients, owned channels) | 2+ paying clients or owned channels with growing audience |
| **4** | Months 6–12 | Compound: 2–3 income streams, sub-contractors, semi-passive | Diversified income; you're operator not editor |

**Phase 3 fork options:**

| Fork | What | Why |
|------|------|-----|
| **A. Agency** | Clip for paying creators on retainer | Most reliable income; recommended first |
| **B. Owned channels** | Build niche short-form channels | Compounds; run in parallel |
| **C. Productize** | SaaS for other clippers | Highest ceiling; fight entrenched players (OpusClip, Submagic) — only with a real differentiator |

**Recommended:** Fork A first (fastest path to stable money), Fork B quietly in parallel as accounts mature.

---

### Realistic earnings (hedged)

| Timeframe | Plausible range | What it depends on |
|-----------|-----------------|-------------------|
| Month 1 | ~$50–300 | Learning curve, low volume |
| Months 2–3 | ~$300–1,500/mo | Consistent volume + cross-posting |
| Months 4–6 | ~$1,000–4,000/mo | Retainers + volume |
| Months 6–12 | $1K–$5K+ | Whether you built clients / a clipper team |

The pipeline removes the production bottleneck. It does **not** remove the consistency requirement. That's the actual difficulty, and no code fixes it.

---

### Marketplace reference

| Marketplace | Model | Typical rate | Notes |
|-------------|-------|-------------|-------|
| **Vyro** | Pay-per-view | ~$3 CPM | MrBeast-backed (Oct 2025); aggregates views across platforms |
| **Whop** | Per-view + affiliate | ~$1.25/1K + % sales | Largest ecosystem; vet each program individually |
| **ClipAffiliates** | Brand-direct per-view | Custom CPM | API-verified views, no minimum threshold |
| **Clipping.net** | Per-view | ~$50/100K views | Often high minimum payout threshold |

**Campaign vetting checklist (before starting any campaign):**
- [ ] Budget remaining healthy (avoid anything 80–90%+ drained).
- [ ] Low / no minimum-view threshold.
- [ ] Multiple platforms allowed (more aggregate views per edit).
- [ ] No long waitlist to start.
- [ ] Platform's cut understood and acceptable.
- [ ] Rates verified on the actual site — they move monthly.

---

### Durability principles

- **Diversify across platforms and income types.** Cross-posting hedges platform risk; multiple income models hedge market risk.
- **Own assets, don't just rent income.** Client relationships and owned channels survive a CPM crash.
- **The pipeline is your moat — keep improving it.** It's the thing non-coding competitors can't replicate.
- **Stay strictly on authorized footage, forever.** One copyright wipeout erases the whole asset base.
- **Treat accounts as real.** Warm them, vary content, respect rate limits.
- **Re-evaluate at every gate.** Downscale or exit cheaply if metrics aren't there.

---

_Strategy basis: Model A (authorized marketplace clipping) + Hybrid-MVP build path as default. Long-term: prove the loop solo → in-source the pipeline → convert it into retainer clients (Fork A) with owned channels compounding in parallel (Fork B). The organizing principle is turning perishable per-view labor into durable assets — client relationships, owned audiences, and the pipeline software — using the software leverage a developer has and most clippers don't._
