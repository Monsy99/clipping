from __future__ import annotations

import logging

from clipforge.config import Settings
from clipforge.models import ClipBundle

log = logging.getLogger(__name__)

_STAGES = [
    ("1", "ingest"),
    ("2", "transcribe"),
    ("3", "select"),
    ("4", "reframe"),
    ("5", "caption"),
    ("6", "render"),
    ("7", "generate_metadata"),
    ("8", "build_bundle"),
    ("9", "track"),
]


def run_pipeline(source_ref: str, settings: Settings) -> list[ClipBundle]:
    """Run all pipeline stages in order and return the produced ClipBundles.

    Each stage is logged before execution. While stages raise NotImplementedError
    the pipeline prints an ordered trace and stops cleanly at the first stub.
    """
    from clipforge.pipeline import (
        caption,
        distribute,
        ingest,
        metadata,
        reframe,
        render,
        select,
        track,
        transcribe,
    )

    try:
        log.info("Stage 1: ingest…")
        video = ingest.ingest(source_ref, settings)

        log.info("Stage 2: transcribe…")
        # Use cached transcript if available — avoids repeated Groq API calls.
        from clipforge.models import Transcript
        cache_path = settings.work_dir / f"{video.source_id}_transcript.json"
        if cache_path.exists():
            log.info("  → cache hit, loading %s", cache_path.name)
            transcript = Transcript.model_validate_json(cache_path.read_text())
        else:
            transcript = transcribe.transcribe(video, settings)
            settings.work_dir.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(transcript.model_dump_json(indent=2))
            log.info("  → transcript cached to %s", cache_path.name)

        log.info("Stage 3: select…")
        import json
        from clipforge.models import ClipCandidate
        candidates_cache = settings.work_dir / f"{video.source_id}_candidates.json"
        if candidates_cache.exists():
            log.info("  → cache hit, loading %s", candidates_cache.name)
            raw = json.loads(candidates_cache.read_text())
            candidates = [ClipCandidate.model_validate(c) for c in raw]
        else:
            candidates = select.select(transcript, video, settings)
            candidates_cache.write_text(
                json.dumps([c.model_dump() for c in candidates], indent=2)
            )
            log.info("  → candidates cached to %s", candidates_cache.name)

        bundles: list[ClipBundle] = []
        for candidate in candidates:
            log.info("Stage 4: reframe  (clip %s)", candidate.source_id)
            reframed_path = reframe.reframe(video, candidate, settings)

            log.info("Stage 5: caption…")
            captioned_path = caption.caption(reframed_path, transcript, candidate, settings)


            log.info("Stage 6: render…")
            rendered_clips = [
                render.render(captioned_path, candidate, platform, settings)
                for platform in settings.default_platforms
            ]

            log.info("Stage 7: generate_metadata…")
            clip_metadata = metadata.generate_metadata(candidate, transcript, settings)

            log.info("Stage 8: build_bundle…")
            bundle = distribute.build_bundle(rendered_clips, clip_metadata, settings)

            log.info("Stage 9: track…")
            track.track(bundle, settings)

            bundles.append(bundle)

        return bundles

    except NotImplementedError as exc:
        log.error("Pipeline halted — stage not yet implemented: %s", exc)
        raise SystemExit(1) from None
