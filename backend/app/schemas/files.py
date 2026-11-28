"""Pydantic-схемы для файлового хранилища и результатов антивирусной проверки (п. 4.11 ТЗ)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FileRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    student_task_id: uuid.UUID | None = None
    uploaded_by: uuid.UUID
    uploader_name: str | None = None
    original_filename: str
    extension: str
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    is_archive: bool
    unpacked_size_bytes: int | None = None
    archive_nesting_level: int | None = 0
    antivirus_status: str
    created_at: datetime
