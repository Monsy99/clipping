"""Clip endpoints — list selected candidates and approve / reject them."""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from clipforge.api.deps import get_current_user, get_db
from clipforge.api.schemas import ClipPatchRequest, ClipResponse
from clipforge.db.models import Clip, ClipStatus, Job

router = APIRouter(tags=["clips"])

_VALID_STATUSES = {s.value for s in ClipStatus}


@router.get("/jobs/{job_id}/clips", response_model=list[ClipResponse])
def list_clips(
    job_id:  UUID,
    user_id: Annotated[UUID, Depends(get_current_user)],
    db:      Annotated[Session, Depends(get_db)],
) -> list[ClipResponse]:
    """List all clip candidates selected for a job, ordered by score."""
    _assert_owns_job(job_id, user_id, db)
    clips = db.exec(
        select(Clip)
        .where(Clip.job_id == job_id)
        .order_by(Clip.score.desc())
    ).all()
    return [ClipResponse.model_validate(c) for c in clips]


@router.patch("/clips/{clip_id}", response_model=ClipResponse)
def patch_clip(
    clip_id: UUID,
    body:    ClipPatchRequest,
    user_id: Annotated[UUID, Depends(get_current_user)],
    db:      Annotated[Session, Depends(get_db)],
) -> ClipResponse:
    """Approve or reject a clip candidate.

    Approved clips will be included when re-rendering; rejected clips are
    excluded. This endpoint is useful before re-running the render stage.
    """
    if body.status not in _VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"status must be one of: {', '.join(sorted(_VALID_STATUSES))}",
        )
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(status_code=404, detail="Clip not found")

    _assert_owns_job(clip.job_id, user_id, db)

    clip.status = ClipStatus(body.status)
    db.add(clip)
    db.commit()
    db.refresh(clip)
    return ClipResponse.model_validate(clip)


# ── helpers ───────────────────────────────────────────────────────────────────

def _assert_owns_job(job_id: UUID, user_id: UUID, db: Session) -> None:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
