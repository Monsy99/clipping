"""Celery application instance.

Import this module to get the configured Celery app. All task modules
import `celery_app` from here so there is a single app object.

Start a worker:
    celery -A clipforge.tasks.celery_app worker --loglevel=info --concurrency=2
"""
from __future__ import annotations

from celery import Celery
from clipforge.config import Settings

_settings = Settings()

celery_app = Celery(
    "clipforge",
    broker=_settings.celery_broker_url,
    backend=_settings.celery_result_backend,
    include=["clipforge.tasks.pipeline"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,          # ack only after the task completes — safe for retries
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1, # one task at a time per worker process
    task_track_started=True,      # lets the API show "processing" immediately
)
