"""Document storage — local filesystem or S3-compatible bucket.

Provides a unified interface for storing and retrieving original document files.
URIs are persisted in the ``documents.storage_uri`` column so every database
row can be traced back to its source binary.

URI schemes
-----------
``file:///abs/path/to/file``  — local filesystem (default for dev/testing)
``s3://bucket/key``           — AWS S3 or any S3-compatible service (MinIO, R2, etc.)

Quick start
-----------
Local (no config needed)::

    storage = LocalStorage(base_dir="./doc_store")

S3 (AWS)::

    storage = S3Storage(bucket="my-kms-docs")

S3-compatible (MinIO)::

    storage = S3Storage(
        bucket="my-kms-docs",
        endpoint_url="http://localhost:9000",
        aws_access_key_id="minioadmin",
        aws_secret_access_key="minioadmin",
    )

Environment variables::

    KMS_STORAGE_BACKEND=local|s3
    KMS_STORAGE_LOCAL_DIR=./doc_store
    KMS_STORAGE_S3_BUCKET=my-kms-docs
    KMS_STORAGE_S3_ENDPOINT=http://localhost:9000   # omit for AWS
    KMS_STORAGE_S3_REGION=us-east-1
    AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY       # standard AWS env vars
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------


class DocumentStorage(ABC):
    """Common interface for all storage backends."""

    @abstractmethod
    def upload(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """
        Upload *data* and store it under *key*.

        Args:
            data:         Raw file bytes.
            key:          Object key / relative path (e.g. ``{doc_id}/report.pdf``).
            content_type: MIME type hint.

        Returns:
            A URI string that can be passed to :meth:`download` or
            :meth:`presigned_url` later.  Format depends on the backend:
            ``file:///…`` or ``s3://bucket/key``.
        """

    @abstractmethod
    def download(self, uri: str) -> bytes:
        """Download and return raw bytes for *uri*."""

    @abstractmethod
    def delete(self, uri: str) -> None:
        """Delete the object at *uri*.  Silently ignores missing objects."""

    @abstractmethod
    def presigned_url(self, uri: str, expires_in: int = 3600) -> str:
        """
        Return a time-limited URL for direct download.

        For local storage this is a ``file://`` URI (no HTTP — callers that
        need an HTTP URL should stream via the API instead).
        For S3 this is a pre-signed HTTPS URL valid for *expires_in* seconds.
        """


# ---------------------------------------------------------------------------
# Local filesystem backend
# ---------------------------------------------------------------------------


class LocalStorage(DocumentStorage):
    """
    Store files in a local directory tree.  Suitable for development and
    single-server deployments.

    URI format: ``file:///absolute/path/to/base_dir/key``
    """

    def __init__(self, base_dir: str = "./doc_store"):
        self._base = Path(base_dir).resolve()
        self._base.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # Normalise and prevent path traversal
        safe_key = Path(key.lstrip("/"))
        resolved = (self._base / safe_key).resolve()
        if not str(resolved).startswith(str(self._base)):
            raise ValueError(f"Key {key!r} escapes the storage root")
        return resolved

    def upload(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest.as_uri()  # file:///abs/path

    def download(self, uri: str) -> bytes:
        path = Path(urlparse(uri).path)
        if not path.exists():
            raise FileNotFoundError(f"Document not found at {uri!r}")
        return path.read_bytes()

    def delete(self, uri: str) -> None:
        path = Path(urlparse(uri).path)
        if path.exists():
            path.unlink()

    def presigned_url(self, uri: str, expires_in: int = 3600) -> str:
        # Local files have no HTTP URL — return the file:// URI as-is.
        # API callers should use the /documents/{id}/download endpoint instead.
        return uri


# ---------------------------------------------------------------------------
# S3 / S3-compatible backend
# ---------------------------------------------------------------------------


class S3Storage(DocumentStorage):
    """
    Store files in AWS S3 or any S3-compatible service (MinIO, Cloudflare R2,
    DigitalOcean Spaces, etc.).

    URI format: ``s3://bucket/key``

    Requires ``boto3`` (install with ``pip install 'ai-skills-kms[s3]'``).
    """

    def __init__(
        self,
        bucket: str,
        endpoint_url: str | None = None,
        region_name: str | None = None,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
    ):
        try:
            import boto3
        except ImportError as exc:
            raise ImportError(
                "boto3 is required for S3 storage: pip install 'ai-skills-kms[s3]'"
            ) from exc

        self._bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region_name,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
        )

    @staticmethod
    def _parse_uri(uri: str) -> tuple[str, str]:
        """Return (bucket, key) from an s3:// URI."""
        parsed = urlparse(uri)
        if parsed.scheme != "s3":
            raise ValueError(f"Expected s3:// URI, got {uri!r}")
        return parsed.netloc, parsed.path.lstrip("/")

    def _to_uri(self, key: str) -> str:
        return f"s3://{self._bucket}/{key}"

    def upload(
        self,
        data: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        self._s3.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return self._to_uri(key)

    def download(self, uri: str) -> bytes:
        bucket, key = self._parse_uri(uri)
        response = self._s3.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()

    def delete(self, uri: str) -> None:
        bucket, key = self._parse_uri(uri)
        self._s3.delete_object(Bucket=bucket, Key=key)

    def presigned_url(self, uri: str, expires_in: int = 3600) -> str:
        bucket, key = self._parse_uri(uri)
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=expires_in,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def create_storage_from_env() -> DocumentStorage | None:
    """
    Build a storage backend from environment variables.

    Returns ``None`` if ``KMS_STORAGE_BACKEND`` is not set (storage disabled —
    original files are not persisted, only extracted text).

    Environment variables::

        KMS_STORAGE_BACKEND        local | s3   (required to enable storage)
        KMS_STORAGE_LOCAL_DIR      path          (local backend, default: ./doc_store)
        KMS_STORAGE_S3_BUCKET      bucket name   (s3 backend, required)
        KMS_STORAGE_S3_ENDPOINT    URL           (s3 backend, omit for AWS)
        KMS_STORAGE_S3_REGION      region        (s3 backend, default: us-east-1)
        AWS_ACCESS_KEY_ID          key id        (s3 backend, or use IAM role)
        AWS_SECRET_ACCESS_KEY      secret        (s3 backend, or use IAM role)
    """
    backend = os.environ.get("KMS_STORAGE_BACKEND", "").lower()
    if not backend:
        return None

    if backend == "local":
        base_dir = os.environ.get("KMS_STORAGE_LOCAL_DIR", "./doc_store")
        return LocalStorage(base_dir=base_dir)

    if backend == "s3":
        bucket = os.environ.get("KMS_STORAGE_S3_BUCKET")
        if not bucket:
            raise ValueError("KMS_STORAGE_S3_BUCKET is required when KMS_STORAGE_BACKEND=s3")
        return S3Storage(
            bucket=bucket,
            endpoint_url=os.environ.get("KMS_STORAGE_S3_ENDPOINT") or None,
            region_name=os.environ.get("KMS_STORAGE_S3_REGION", "us-east-1"),
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID") or None,
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY") or None,
        )

    raise ValueError(f"Unknown KMS_STORAGE_BACKEND value {backend!r}. Use 'local' or 's3'.")
