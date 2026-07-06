"""S3-compatible storage client.

Works with Supabase Storage, Cloudflare R2, and AWS S3 — all use the same
S3 API. Configure via environment variables:
  STORAGE_ENDPOINT_URL  — e.g. https://xyz.supabase.co/storage/v1/s3
  STORAGE_ACCESS_KEY
  STORAGE_SECRET_KEY
  STORAGE_BUCKET        — defaults to "clipforge"
"""
from __future__ import annotations

from pathlib import Path


class StorageClient:
    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
    ) -> None:
        import boto3
        from botocore.config import Config

        self._bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(signature_version="s3v4"),
        )

    @classmethod
    def from_settings(cls, settings) -> "StorageClient":
        return cls(
            endpoint_url=settings.storage_endpoint_url,
            access_key=settings.storage_access_key,
            secret_key=settings.storage_secret_key,
            bucket=settings.storage_bucket,
        )

    def upload(self, local_path: Path, storage_key: str) -> str:
        """Upload a local file to storage. Returns the storage key."""
        self._s3.upload_file(str(local_path), self._bucket, storage_key)
        return storage_key

    def upload_bytes(self, data: bytes, storage_key: str) -> str:
        """Upload raw bytes to storage. Returns the storage key."""
        import io
        self._s3.upload_fileobj(io.BytesIO(data), self._bucket, storage_key)
        return storage_key

    def download(self, storage_key: str, local_path: Path) -> None:
        """Download a storage object to a local file."""
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._s3.download_file(self._bucket, storage_key, str(local_path))

    def exists(self, storage_key: str) -> bool:
        """Return True if the object exists in storage."""
        import botocore.exceptions
        try:
            self._s3.head_object(Bucket=self._bucket, Key=storage_key)
            return True
        except botocore.exceptions.ClientError:
            return False

    def presigned_url(self, storage_key: str, expires_in: int = 3600) -> str:
        """Return a pre-signed GET URL valid for `expires_in` seconds."""
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": storage_key},
            ExpiresIn=expires_in,
        )

    def delete(self, storage_key: str) -> None:
        self._s3.delete_object(Bucket=self._bucket, Key=storage_key)
