"""Job endpoints — create, list, and inspect pipeline jobs."""
from __future__ import annotations

import uuid
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlmodel import Session, select

from clipforge.api.deps import get_current_user, get_db, get_settings, get_storage
from clipforge.api.schemas import JobListResponse, JobResponse
from clipforge.config import Settings
from clipforge.db.models import Clip, Job, JobStatus
from clipforge.storage.client import StorageClient

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    file:     UploadFile,
    user_id:  Annotated[UUID, Depends(get_current_user)],
    db:       Annotated[Session, Depends(get_db)],
    storage:  Annotated[StorageClient, Depends(get_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> JobResponse:
    """Upload a source video and start the pipeline.

    Returns immediately with a job ID. Poll GET /jobs/{id} for progress.
    """
    # Validate file type
    allowed = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
    suffix = "." + (file.filename or "").rsplit(".", 1)[-1].lower()
    if suffix not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(allowed))}",
        )

    job_id = uuid.uuid4()
    storage_key = f"jobs/{job_id}/source/{file.filename}"

    # Stream upload directly to storage
    storage._s3.upload_fileobj(file.file, storage._bucket, storage_key)

    # Create DB record
    job = Job(
        id=job_id,
        user_id=user_id,
        source_filename=file.filename or "video.mp4",
        storage_prefix=f"jobs/{job_id}/",
        status=JobStatus.pending,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    # Kick off the async pipeline
    from clipforge.tasks.pipeline import run_pipeline
    task = run_pipeline.delay(str(job_id), storage_key)

    job.celery_task_id = task.id
    db.add(job)
    db.commit()
    db.refresh(job)

    return _job_response(job, db)


@router.get("", response_model=JobListResponse)
def list_jobs(
    user_id: Annotated[UUID, Depends(get_current_user)],
    db:      Annotated[Session, Depends(get_db)],
) -> JobListResponse:
    """List all jobs belonging to the authenticated user."""
    jobs = db.exec(
        select(Job).where(Job.user_id == user_id).order_by(Job.created_at.desc())
    ).all()
    return JobListResponse(
        jobs=[_job_response(j, db) for j in jobs],
        total=len(jobs),
    )


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id:  UUID,
    user_id: Annotated[UUID, Depends(get_current_user)],
    db:      Annotated[Session, Depends(get_db)],
) -> JobResponse:
    """Get the current status and stage of a job."""
    job = _get_owned_job(job_id, user_id, db)
    return _job_response(job, db)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(
    job_id:  UUID,
    user_id: Annotated[UUID, Depends(get_current_user)],
    db:      Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageClient, Depends(get_storage)],
) -> None:
    """Delete a job and all its associated storage objects."""
    job = _get_owned_job(job_id, user_id, db)

    # Revoke the Celery task if still running
    if job.celery_task_id:
        from clipforge.tasks.celery_app import celery_app
        celery_app.control.revoke(job.celery_task_id, terminate=True)

    db.delete(job)
    db.commit()


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_owned_job(job_id: UUID, user_id: UUID, db: Session) -> Job:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _job_response(job: Job, db: Session) -> JobResponse:
    clips_count = db.exec(select(Clip).where(Clip.job_id == job.id)).all()
    return JobResponse(
        id=job.id,
        status=job.status,
        current_stage=job.current_stage,
        source_filename=job.source_filename,
        duration_s=job.duration_s,
        created_at=job.created_at,
        updated_at=job.updated_at,
        clips_count=len(clips_count),
    )
