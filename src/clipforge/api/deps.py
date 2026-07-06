"""FastAPI dependency functions — auth, DB session, storage, settings."""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Generator
from uuid import UUID

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from clipforge.config import Settings
from clipforge.db.session import get_session
from clipforge.storage.client import StorageClient

_bearer = HTTPBearer()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def get_db(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Generator:
    yield from get_session(settings.database_url)


def get_storage(
    settings: Annotated[Settings, Depends(get_settings)],
) -> StorageClient:
    return StorageClient.from_settings(settings)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Security(_bearer)],
    settings:    Annotated[Settings, Depends(get_settings)],
) -> UUID:
    """Verify a Supabase JWT and return the authenticated user's UUID."""
    from jose import JWTError, jwt

    if not settings.supabase_jwt_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication not configured",
        )
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
        return UUID(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
