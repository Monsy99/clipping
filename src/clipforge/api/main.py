"""FastAPI application entry point.

Start locally:
    uvicorn clipforge.api.main:app --reload --port 8000

Interactive docs:
    http://localhost:8000/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from clipforge.api.routers import bundles, clips, jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    from clipforge.config import Settings
    from clipforge.db.session import init_db
    s = Settings()
    if s.database_url:
        init_db(s.database_url)
    yield


app = FastAPI(
    title="ClipForge API",
    description="Automated long-video → short vertical clips pipeline",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to your frontend domain in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jobs.router)
app.include_router(clips.router)
app.include_router(bundles.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}
