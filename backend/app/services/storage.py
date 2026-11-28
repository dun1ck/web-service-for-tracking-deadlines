"""Адаптер объектного хранилища файлов: S3 / MinIO с автоматическим локальным fallback."""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


class BaseStorage:
    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        raise NotImplementedError

    def get_object(self, key: str) -> bytes:
        raise NotImplementedError

    def delete_object(self, key: str) -> None:
        raise NotImplementedError


class LocalDiskStorage(BaseStorage):
    """Локальное файловое хранилище (используется в разработке, если MinIO/S3 недоступен)."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        target = (self.base_path / key).resolve()
        if not str(target).startswith(str(self.base_path)):
            raise ValueError("Invalid storage key")
        return target

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get_object(self, key: str) -> bytes:
        target = self._safe_path(key)
        if not target.exists():
            raise FileNotFoundError(key)
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._safe_path(key)
        if target.exists():
            target.unlink()


class S3Storage(BaseStorage):
    """Объектное хранилище S3 / MinIO через boto3 (п. 4.11 ТЗ)."""

    def __init__(self) -> None:
        import boto3
        from botocore.exceptions import ClientError

        self.bucket = settings.S3_BUCKET_NAME
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
        )
        # Проверяем доступность и создаём бакет, если его ещё нет
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.client.create_bucket(Bucket=self.bucket)

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get_object(self, key: str) -> bytes:
        resp = self.client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def delete_object(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


_storage_instance: BaseStorage | None = None


def get_storage() -> BaseStorage:
    """Возвращает настроенное хранилище (S3/MinIO или локальный диск в режиме auto)."""
    global _storage_instance
    if _storage_instance is not None:
        return _storage_instance

    backend = settings.STORAGE_BACKEND.lower()
    if backend == "local":
        _storage_instance = LocalDiskStorage(settings.LOCAL_STORAGE_DIR)
        return _storage_instance

    if backend in ("s3", "auto"):
        try:
            _storage_instance = S3Storage()
            return _storage_instance
        except Exception as exc:
            if backend == "s3":
                raise
            logger.warning("S3/MinIO недоступен (%s), используется локальное хранилище", exc)
            _storage_instance = LocalDiskStorage(settings.LOCAL_STORAGE_DIR)
            return _storage_instance

    _storage_instance = LocalDiskStorage(settings.LOCAL_STORAGE_DIR)
    return _storage_instance
