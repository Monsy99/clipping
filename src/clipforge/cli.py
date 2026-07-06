from __future__ import annotations

from pathlib import Path

import typer

from clipforge import __version__
from clipforge.logging_setup import configure_logging

app = typer.Typer(
    name="clipforge",
    help="Automated pipeline: long video → short vertical clips.",
    no_args_is_help=True,
)


def _settings():
    from clipforge.config import Settings
    return Settings()


# ─── Top-level commands ───────────────────────────────────────────────────────

@app.command()
def version():
    """Print the installed clipforge version."""
    typer.echo(f"clipforge {__version__}")


@app.command()
def run(
    source_ref: str = typer.Argument(..., help="Path, URL, or campaign file for the source video."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
):
    """Run the full pipeline: ingest → transcribe → select → reframe → caption → render → distribute → track."""
    import logging
    configure_logging(logging.DEBUG if verbose else logging.INFO)
    from clipforge.pipeline.orchestrator import run_pipeline
    run_pipeline(source_ref, _settings())


# ─── Per-stage subcommands (for isolated testing) ─────────────────────────────

@app.command()
def ingest(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
):
    """Stage 1 — ingest a source video."""
    configure_logging()
    from clipforge.pipeline.ingest import ingest as _ingest
    result = _ingest(source_ref, _settings())
    typer.echo(result.model_dump_json(indent=2))


@app.command()
def transcribe(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
    save: bool = typer.Option(True, help="Save transcript JSON to data/work/."),
):
    """Stage 1+2 — ingest then transcribe a source video. Saves transcript to data/work/."""
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.transcribe import transcribe as _transcribe

    video = _ingest(source_ref, s)
    transcript = _transcribe(video, s)

    if save:
        s.work_dir.mkdir(parents=True, exist_ok=True)
        out_path = s.work_dir / f"{video.source_id}_transcript.json"
        out_path.write_text(transcript.model_dump_json(indent=2))
        typer.echo(f"Transcript saved → {out_path}")
        typer.echo(f"Words: {len(transcript.words)}  |  Preview: {transcript.text[:120]}…")
    else:
        typer.echo(transcript.model_dump_json(indent=2))


@app.command()
def select(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
    save: bool = typer.Option(True, help="Save candidates JSON to data/work/."),
    fresh: bool = typer.Option(
        False, "--fresh",
        help="Find new clips that avoid existing selections and explore different emotional angles.",
    ),
    fresh_file: str = typer.Option(
        "", "--fresh-file",
        help="Save fresh candidates to this filename (default: {id}_candidates_fresh.json).",
    ),
):
    """Stage 1+2+3 — ingest, load cached transcript, select clip candidates.

    Use --fresh to get a second batch that avoids the existing selections and
    actively seeks different emotional angles (funny, shocking, informative, etc.).
    """
    configure_logging()
    import json
    s = _settings()
    from clipforge.models import ClipCandidate, Transcript
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.select import select as _select

    video = _ingest(source_ref, s)

    cache_path = s.work_dir / f"{video.source_id}_transcript.json"
    if not cache_path.exists():
        typer.echo(f"No cached transcript found at {cache_path}. Run `clipforge transcribe` first.", err=True)
        raise typer.Exit(1)
    transcript = Transcript.model_validate_json(cache_path.read_text())

    excluded: list[ClipCandidate] = []
    if fresh:
        existing_path = s.work_dir / f"{video.source_id}_candidates.json"
        if existing_path.exists():
            excluded = [ClipCandidate.model_validate(c) for c in json.loads(existing_path.read_text())]
            typer.echo(f"Fresh mode: avoiding {len(excluded)} existing clips, seeking new angles…")
        else:
            typer.echo("No existing candidates found — running standard selection.", err=True)

    candidates = _select(transcript, video, s, excluded=excluded if fresh else None)

    if save:
        s.work_dir.mkdir(parents=True, exist_ok=True)
        if fresh:
            fname = fresh_file or f"{video.source_id}_candidates_fresh.json"
            out_path = s.work_dir / fname
        else:
            out_path = s.work_dir / f"{video.source_id}_candidates.json"
        out_path.write_text(json.dumps([c.model_dump() for c in candidates], indent=2))
        typer.echo(f"Candidates saved → {out_path}")
        for c in candidates:
            typer.echo(f"  [{c.score:.2f}] {c.start_s:.0f}s–{c.end_s:.0f}s  {c.hook[:70]}")
    else:
        typer.echo(json.dumps([c.model_dump() for c in candidates], indent=2))


@app.command()
def reframe(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
):
    """Stage 4 — reframe all selected candidates to 9:16. Loads candidates from cache."""
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.reframe import reframe as _reframe
    from clipforge.models import ClipCandidate

    video = _ingest(source_ref, s)
    candidates_path = s.work_dir / f"{video.source_id}_candidates.json"
    if not candidates_path.exists():
        typer.echo(f"No candidates found. Run `clipforge select` first.", err=True)
        raise typer.Exit(1)

    candidates = [ClipCandidate.model_validate(c) for c in json.loads(candidates_path.read_text())]
    typer.echo(f"Reframing {len(candidates)} candidates…")
    for c in candidates:
        path = _reframe(video, c, s)
        typer.echo(f"  ✓ {path.name}")


@app.command()
def caption(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
):
    """Stage 5 — burn word-synced captions into all reframed candidates."""
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.caption import caption as _caption
    from clipforge.models import ClipCandidate, Transcript

    video = _ingest(source_ref, s)

    transcript_path = s.work_dir / f"{video.source_id}_transcript.json"
    if not transcript_path.exists():
        typer.echo("No cached transcript. Run `clipforge transcribe` first.", err=True)
        raise typer.Exit(1)
    transcript = Transcript.model_validate_json(transcript_path.read_text())

    candidates_path = s.work_dir / f"{video.source_id}_candidates.json"
    if not candidates_path.exists():
        typer.echo("No candidates. Run `clipforge select` first.", err=True)
        raise typer.Exit(1)
    candidates = [ClipCandidate.model_validate(c) for c in json.loads(candidates_path.read_text())]

    typer.echo(f"Captioning {len(candidates)} clips…")
    for c in candidates:
        slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"
        reframed = s.work_dir / f"{slug}_reframed.mp4"
        if not reframed.exists():
            typer.echo(f"  ⚠ reframed clip missing for {slug} — run `clipforge reframe` first", err=True)
            continue
        result = _caption(reframed, transcript, c, s)
        typer.echo(f"  ✓ {result.name}")


@app.command()
def render(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
    force: bool = typer.Option(False, "--force", help="Delete existing renders and re-encode."),
):
    """Stage 6 — render all candidates to all platform formats.

    Uses the captioned clip if available, otherwise falls back to the reframed clip.
    Use --force to re-render after adding captions.
    """
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.render import render as _render
    from clipforge.models import ClipCandidate, Platform

    video = _ingest(source_ref, s)
    candidates_path = s.work_dir / f"{video.source_id}_candidates.json"
    if not candidates_path.exists():
        typer.echo("No candidates found. Run `clipforge select` first.", err=True)
        raise typer.Exit(1)

    candidates = [ClipCandidate.model_validate(c) for c in json.loads(candidates_path.read_text())]
    typer.echo(f"Rendering {len(candidates)} clips × {len(list(Platform))} platforms…")

    for c in candidates:
        slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"
        # Prefer captioned clip; fall back to reframed if caption hasn't run yet.
        captioned = s.work_dir / f"{slug}_captioned.mp4"
        reframed = s.work_dir / f"{slug}_reframed.mp4"
        source_clip = captioned if captioned.exists() else reframed
        if not source_clip.exists():
            typer.echo(f"  ⚠ no clip found for {slug} — run `clipforge reframe` first", err=True)
            continue
        for platform in Platform:
            out = s.out_dir / f"{slug}_{platform.value}.mp4"
            if force and out.exists():
                out.unlink()
            result = _render(source_clip, c, platform, s)
            typer.echo(f"  ✓ {result.path.name}")


@app.command()
def metadata(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
):
    """Stage 7 — generate platform titles, descriptions and hashtags for all clips."""
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.metadata import generate_metadata
    from clipforge.models import ClipCandidate, Transcript

    video = _ingest(source_ref, s)

    transcript_path = s.work_dir / f"{video.source_id}_transcript.json"
    if not transcript_path.exists():
        typer.echo("No cached transcript. Run `clipforge transcribe` first.", err=True)
        raise typer.Exit(1)
    transcript = Transcript.model_validate_json(transcript_path.read_text())

    candidates_path = s.work_dir / f"{video.source_id}_candidates.json"
    if not candidates_path.exists():
        typer.echo("No candidates. Run `clipforge select` first.", err=True)
        raise typer.Exit(1)
    candidates = [ClipCandidate.model_validate(c) for c in json.loads(candidates_path.read_text())]

    typer.echo(f"Generating metadata for {len(candidates)} clips…")
    for c in candidates:
        slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"
        results = generate_metadata(c, transcript, s)
        for m in results:
            typer.echo(f"  [{m.platform.value}] {m.title}")


@app.command()
def distribute(
    source_ref: str = typer.Argument(..., help="Path or filename inside inbox_dir."),
    force_metadata: bool = typer.Option(False, "--force-metadata", help="Re-generate metadata even if cached."),
):
    """Stages 7+8 — generate metadata and package clips into posting-ready folders.

    Reads existing renders from data/out/, generates titles/descriptions/hashtags
    via Claude (cached), then writes data/out/bundles/{n:02d}_{title}/ folders
    containing the platform videos and copy-paste post text files.

    Run `clipforge render` before this command.
    """
    configure_logging()
    import json
    s = _settings()
    from clipforge.pipeline.ingest import ingest as _ingest
    from clipforge.pipeline.metadata import generate_metadata
    from clipforge.pipeline.distribute import build_bundle
    from clipforge.models import ClipCandidate, Platform, RenderedClip, Transcript

    video = _ingest(source_ref, s)

    transcript_path = s.work_dir / f"{video.source_id}_transcript.json"
    if not transcript_path.exists():
        typer.echo("No cached transcript. Run `clipforge transcribe` first.", err=True)
        raise typer.Exit(1)
    transcript = Transcript.model_validate_json(transcript_path.read_text())

    candidates_path = s.work_dir / f"{video.source_id}_candidates.json"
    if not candidates_path.exists():
        typer.echo("No candidates. Run `clipforge select` first.", err=True)
        raise typer.Exit(1)
    candidates = [ClipCandidate.model_validate(c) for c in json.loads(candidates_path.read_text())]

    if force_metadata:
        for c in candidates:
            slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"
            cache = s.work_dir / f"{slug}_metadata.json"
            cache.unlink(missing_ok=True)

    typer.echo(f"Distributing {len(candidates)} clips…")
    bundles_created = 0

    for idx, c in enumerate(candidates, start=1):
        slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"

        # Collect rendered files for this clip across all platforms
        rendered: list[RenderedClip] = []
        missing: list[str] = []
        for platform in Platform:
            render_path = s.out_dir / f"{slug}_{platform.value}.mp4"
            if render_path.exists():
                rendered.append(RenderedClip(
                    path=render_path,
                    candidate=c,
                    platform=platform,
                    width=1080,
                    height=1920,
                    duration_s=c.end_s - c.start_s,
                ))
            else:
                missing.append(platform.value)

        if missing:
            typer.echo(
                f"  ⚠ clip {slug}: missing renders for {', '.join(missing)} "
                f"— run `clipforge render` first",
                err=True,
            )
            if not rendered:
                continue

        # Generate (or load cached) metadata
        try:
            clip_metadata = generate_metadata(c, transcript, s)
        except Exception as exc:
            typer.echo(f"  ⚠ metadata failed for {slug}: {exc} — skipping", err=True)
            continue
        if not clip_metadata:
            typer.echo(f"  ⚠ no metadata for {slug} — skipping", err=True)
            continue

        bundle = build_bundle(rendered, clip_metadata, idx, s)
        bundles_created += 1

        best_title = next(
            (m.title for m in clip_metadata if m.platform == Platform.tiktok),
            clip_metadata[0].title,
        )
        typer.echo(f"  ✓ [{idx:02d}] {best_title[:60]}")

    typer.echo(f"\n{bundles_created} bundle(s) → {s.out_dir / 'bundles'}")
