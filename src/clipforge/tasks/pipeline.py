"""Celery task that runs the full ClipForge pipeline for a single job.

Flow:
  1. Download source video from S3 → local temp dir
  2. Run each pipeline stage (ingest → transcribe → select → reframe →
     caption → render → metadata) using the existing stage functions
  3. Upload all outputs back to S3
  4. Persist clip/render/bundle records to the database
  5. Update job.status / job.current_stage throughout

The pipeline functions are completely unchanged — they still work with local
Path objects; the Celery task handles all S3 I/O around them.
"""
from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import UUID

from clipforge.tasks.celery_app import celery_app

log = logging.getLogger(__name__)


def _update_job(session, job_id: UUID, **kwargs) -> None:
    from clipforge.db.models import Job
    job = session.get(Job, job_id)
    if job is None:
        raise RuntimeError(f"Job {job_id} not found in database")
    for k, v in kwargs.items():
        setattr(job, k, v)
    job.updated_at = datetime.utcnow()
    session.add(job)
    session.commit()


@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def run_pipeline(self, job_id: str, source_storage_key: str) -> dict:
    """Run all pipeline stages for a job and persist results to the database.

    Args:
        job_id:             UUID string of the Job row.
        source_storage_key: S3 key of the uploaded source video.
    """
    from clipforge.config import Settings
    from clipforge.db.models import BundleItem, Clip, Job, JobStatus, Render
    from clipforge.db.session import session_context
    from clipforge.models import ClipCandidate, SourceVideo
    from clipforge.pipeline.caption import caption as caption_stage
    from clipforge.pipeline.ingest import ingest as ingest_stage
    from clipforge.pipeline.metadata import generate_metadata as metadata_stage
    from clipforge.pipeline.reframe import reframe as reframe_stage
    from clipforge.pipeline.render import render as render_stage
    from clipforge.pipeline.select import select as select_stage
    from clipforge.pipeline.transcribe import transcribe as transcribe_stage
    from clipforge.storage.client import StorageClient

    settings = Settings()
    storage  = StorageClient.from_settings(settings)
    job_uuid = UUID(job_id)

    def stage(name: str):
        with session_context(settings.database_url) as session:
            _update_job(session, job_uuid, current_stage=name, status=JobStatus.processing)
        log.info("[job=%s] stage: %s", job_id, name)

    try:
        with tempfile.TemporaryDirectory(prefix=f"clipforge_job_{job_id[:8]}_") as tmp:
            tmp_path = Path(tmp)
            work_dir = tmp_path / "work"
            out_dir  = tmp_path / "out"

            # Settings pointing at temp dirs — pipeline stage functions unchanged
            stage_settings = Settings(
                work_dir=work_dir,
                out_dir=out_dir,
                inbox_dir=tmp_path / "inbox",
            )

            # ── Stage 1: ingest ───────────────────────────────────────────────
            stage("ingest")
            source_path = tmp_path / "source.mp4"
            storage.download(source_storage_key, source_path)
            video = ingest_stage(str(source_path), stage_settings)

            with session_context(settings.database_url) as session:
                _update_job(
                    session, job_uuid,
                    source_id=video.source_id,
                    duration_s=video.duration_s,
                    storage_prefix=f"jobs/{job_id}/",
                )

            # ── Stage 2: transcribe ───────────────────────────────────────────
            stage("transcribe")
            transcript = transcribe_stage(video, stage_settings)

            # Cache transcript in S3 so it can be re-used if the worker restarts
            transcript_key = f"jobs/{job_id}/work/transcript.json"
            storage.upload_bytes(
                transcript.model_dump_json(indent=2).encode(),
                transcript_key,
            )

            # ── Stage 3: select ───────────────────────────────────────────────
            stage("select")
            candidates = select_stage(transcript, video, stage_settings)

            # Persist candidates to DB
            clip_map: dict[str, UUID] = {}  # slug → clip DB id
            with session_context(settings.database_url) as session:
                for c in candidates:
                    clip = Clip(
                        job_id=job_uuid,
                        source_id=c.source_id,
                        start_s=c.start_s,
                        end_s=c.end_s,
                        hook=c.hook,
                        why_viral=c.why_viral,
                        score=c.score,
                        title_idea=c.title_idea,
                    )
                    session.add(clip)
                    session.flush()
                    slug = f"{c.source_id}_{c.start_s:.0f}_{c.end_s:.0f}"
                    clip_map[slug] = clip.id
                session.commit()

            # ── Stages 4–7: per clip ──────────────────────────────────────────
            total = len(candidates)
            for i, candidate in enumerate(candidates, start=1):
                slug    = f"{candidate.source_id}_{candidate.start_s:.0f}_{candidate.end_s:.0f}"
                clip_id = clip_map[slug]

                # Stage 4: reframe
                stage(f"reframe {i}/{total}")
                reframed_path = reframe_stage(video, candidate, stage_settings)

                # Stage 5: caption
                stage(f"caption {i}/{total}")
                captioned_path = caption_stage(reframed_path, transcript, candidate, stage_settings)

                # Stage 6: render
                stage(f"render {i}/{total}")
                for platform in settings.default_platforms:
                    rendered = render_stage(captioned_path, candidate, platform, stage_settings)
                    render_key = f"jobs/{job_id}/renders/{clip_id}/{platform.value}.mp4"
                    storage.upload(rendered.path, render_key)

                    with session_context(settings.database_url) as session:
                        render_row = Render(
                            clip_id=clip_id,
                            platform=platform.value,
                            storage_path=render_key,
                            size_bytes=rendered.path.stat().st_size,
                        )
                        session.add(render_row)
                        session.commit()

                # Stage 7: metadata
                stage(f"metadata {i}/{total}")
                clip_metadata = metadata_stage(candidate, transcript, stage_settings)

                with session_context(settings.database_url) as session:
                    for meta in clip_metadata:
                        bundle = BundleItem(
                            clip_id=clip_id,
                            platform=meta.platform.value,
                            post_title=meta.title,
                            post_description=meta.description,
                            post_hashtags=meta.hashtags,
                        )
                        session.add(bundle)
                    session.commit()

            # ── Done ──────────────────────────────────────────────────────────
            with session_context(settings.database_url) as session:
                _update_job(
                    session, job_uuid,
                    status=JobStatus.done,
                    current_stage=None,
                )
            log.info("[job=%s] pipeline complete — %d clips processed", job_id, total)
            return {"job_id": job_id, "clips": total}

    except Exception as exc:
        log.exception("[job=%s] pipeline failed: %s", job_id, exc)
        try:
            with session_context(settings.database_url) as session:
                from clipforge.db.models import JobStatus as JS
                _update_job(
                    session, job_uuid,
                    status=JS.failed,
                    error_message=str(exc)[:2000],
                )
        except Exception:
            pass
        raise self.retry(exc=exc)
