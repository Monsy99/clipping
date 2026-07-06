"""Bundle endpoints — retrieve posting-ready content for each clip.

Returns pre-signed download URLs for the rendered videos and the copy-paste
post text for each platform. No files are downloaded to the server.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from clipforge.api.deps import get_current_user, get_db, get_storage
from clipforge.api.schemas import BundleItemResponse, ClipBundleResponse
from clipforge.db.models import BundleItem, Clip, Job, Render
from clipforge.storage.client import StorageClient

router = APIRouter(tags=["bundles"])


@router.get("/jobs/{job_id}/bundles", response_model=list[ClipBundleResponse])
def list_bundles(
    job_id:   UUID,
    user_id:  Annotated[UUID, Depends(get_current_user)],
    db:       Annotated[Session, Depends(get_db)],
    storage:  Annotated[StorageClient, Depends(get_storage)],
) -> list[ClipBundleResponse]:
    """Return all clip bundles for a completed job.

    Each bundle contains:
    - Pre-signed download URLs for each platform video (valid 1 hour)
    - Copy-paste post text for each platform
    """
    job = db.get(Job, job_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")

    clips = db.exec(
        select(Clip)
        .where(Clip.job_id == job_id)
        .order_by(Clip.score.desc())
    ).all()

    result: list[ClipBundleResponse] = []

    for clip in clips:
        renders     = db.exec(select(Render).where(Render.clip_id == clip.id)).all()
        bundle_items = db.exec(select(BundleItem).where(BundleItem.clip_id == clip.id)).all()

        render_urls: dict[str, str] = {}
        for r in renders:
            try:
                render_urls[r.platform] = storage.presigned_url(r.storage_path)
            except Exception:
                render_urls[r.platform] = ""

        platforms: list[BundleItemResponse] = []
        for bi in bundle_items:
            tags = " ".join(f"#{h}" for h in bi.post_hashtags)
            post_text = f"{bi.post_title}\n\n{bi.post_description}\n\n{tags}\n"
            platforms.append(BundleItemResponse(
                platform=bi.platform,
                post_title=bi.post_title,
                post_description=bi.post_description,
                post_hashtags=bi.post_hashtags,
                post_text=post_text,
                download_url=render_urls.get(bi.platform),
            ))

        result.append(ClipBundleResponse(
            clip_id=clip.id,
            hook=clip.hook,
            score=clip.score,
            platforms=sorted(platforms, key=lambda p: p.platform),
        ))

    return result
