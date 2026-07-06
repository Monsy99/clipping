"""Database session management.

Uses synchronous SQLAlchemy (psycopg2) which works in both FastAPI
(via thread-pool executor) and Celery workers without any extra setup.

Two session helpers:
  get_session()     — generator for FastAPI Depends()
  session_context() — context manager for Celery tasks and scripts
"""
from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlmodel import Session, SQLModel, create_engine

_engine = None


def get_engine(database_url: str):
    global _engine
    if _engine is None:
        _engine = create_engine(
            database_url,
            pool_pre_ping=True,   # detect stale connections
            pool_size=5,
            max_overflow=10,
        )
    return _engine


def init_db(database_url: str) -> None:
    """Create all tables if they do not exist. Called once on API startup."""
    from clipforge.db import models as _  # noqa: F401 — ensure models are imported
    engine = get_engine(database_url)
    SQLModel.metadata.create_all(engine)


def get_session(database_url: str) -> Generator[Session, None, None]:
    """Yield a SQLModel session. Designed for FastAPI Depends()."""
    engine = get_engine(database_url)
    with Session(engine) as session:
        yield session


@contextmanager
def session_context(database_url: str) -> Generator[Session, None, None]:
    """Context manager for Celery tasks and scripts.

    Usage:
        with session_context(settings.database_url) as session:
            session.add(obj)
            session.commit()
    """
    engine = get_engine(database_url)
    with Session(engine) as session:
        yield session
