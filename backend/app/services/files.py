"""Сервисный слой файлового хранилища с антивирусной проверкой и RBAC (п. 4.11 ТЗ)."""

from __future__ import annotations

import os
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ROLE_STAROSTA
from app.core.timeutils import as_aware
from app.models import FileRecord, StudentTask, Subject, Task, User
from app.schemas.files import FileRecordOut
from app.services.audit import write_audit
from app.services.file_security import FileSecurityError, inspect_uploaded_file
from app.services.storage import BaseStorage, get_storage


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _resolve_target_entities(
    db: Session,
    user: User,
    *,
    subject_id: uuid.UUID | None,
    task_id: uuid.UUID | None,
    as_submission: bool,
) -> tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID | None]:
    """Проверяет права доступа и привязку файла к предмету, заданию или сдаче студента."""
    if subject_id is None and task_id is None:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "MISSING_TARGET",
            "Укажите subject_id или task_id для привязки файла",
        )

    resolved_subject_id: uuid.UUID | None = None
    resolved_task_id: uuid.UUID | None = None
    resolved_student_task_id: uuid.UUID | None = None

    if task_id is not None:
        task = db.get(Task, task_id)
        if task is None:
            raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено")
        subj = db.get(Subject, task.subject_id)
        if subj is None or subj.group_id != user.group_id:
            raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено в вашей группе")

        resolved_subject_id = subj.id
        resolved_task_id = task.id

        if as_submission:
            st = db.scalar(
                select(StudentTask).where(
                    StudentTask.task_id == task.id,
                    StudentTask.student_id == user.id,
                )
            )
            if st is None:
                raise _error(
                    status.HTTP_404_NOT_FOUND,
                    "STUDENT_TASK_NOT_FOUND",
                    "Карточка сдачи задания для текущего пользователя не найдена",
                )
            resolved_student_task_id = st.id
        else:
            # Методички к заданию может загружать только староста
            if user.role != ROLE_STAROSTA:
                raise _error(
                    status.HTTP_403_FORBIDDEN,
                    "FORBIDDEN_ROLE",
                    "Загружать методические материалы к заданию может только староста",
                )
    elif subject_id is not None:
        if user.role != ROLE_STAROSTA:
            raise _error(
                status.HTTP_403_FORBIDDEN,
                "FORBIDDEN_ROLE",
                "Загружать материалы дисциплины может только староста",
            )
        subj = db.get(Subject, subject_id)
        if subj is None or subj.group_id != user.group_id:
            raise _error(status.HTTP_404_NOT_FOUND, "SUBJECT_NOT_FOUND", "Дисциплина не найдена в вашей группе")
        resolved_subject_id = subj.id

    return resolved_subject_id, resolved_task_id, resolved_student_task_id


def upload_file(
    db: Session,
    *,
    user: User,
    filename: str,
    content_type: str | None,
    data: bytes,
    subject_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    as_submission: bool = False,
    storage: BaseStorage | None = None,
) -> FileRecordOut:
    """Выполняет антивирусную инспекцию файла/архива, сохраняет в S3/MinIO и регистрирует в БД."""
    resolved_subj, resolved_task, resolved_st = _resolve_target_entities(
        db,
        user,
        subject_id=subject_id,
        task_id=task_id,
        as_submission=as_submission,
    )

    safe_name = os.path.basename(filename.strip())[:255] or "file"

    try:
        inspection = inspect_uploaded_file(safe_name, data)
    except FileSecurityError as exc:
        write_audit(
            db,
            action="FILE_REJECTED_SECURITY",
            entity_type="file",
            actor_id=user.id,
            group_id=user.group_id,
            new_values={
                "filename": safe_name,
                "code": exc.code,
                "antivirus_status": exc.antivirus_status,
                "reason": exc.message,
            },
        )
        db.commit()
        raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.code, exc.message) from exc

    file_id = uuid.uuid4()
    storage_key = f"groups/{user.group_id}/{file_id}.{inspection.extension}"
    mime = (content_type or "application/octet-stream")[:100]

    store = storage or get_storage()
    store.put_object(storage_key, data, content_type=mime)

    record = FileRecord(
        id=file_id,
        subject_id=resolved_subj,
        task_id=resolved_task,
        student_task_id=resolved_st,
        uploaded_by=user.id,
        original_filename=safe_name,
        storage_key=storage_key,
        extension=inspection.extension,
        mime_type=mime,
        size_bytes=inspection.size_bytes,
        sha256_checksum=inspection.sha256_checksum,
        is_archive=inspection.is_archive,
        unpacked_size_bytes=inspection.unpacked_size_bytes,
        archive_nesting_level=inspection.archive_nesting_level,
        antivirus_status=inspection.antivirus_status,
    )
    db.add(record)

    write_audit(
        db,
        action="FILE_UPLOADED",
        entity_type="file",
        entity_id=record.id,
        actor_id=user.id,
        group_id=user.group_id,
        new_values={
            "filename": safe_name,
            "size_bytes": inspection.size_bytes,
            "is_archive": inspection.is_archive,
            "antivirus_status": inspection.antivirus_status,
        },
    )
    db.commit()
    db.refresh(record)

    out = FileRecordOut.model_validate(record)
    out.uploader_name = user.full_name
    return out


def list_files(
    db: Session,
    *,
    user: User,
    subject_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    student_task_id: uuid.UUID | None = None,
    materials_only: bool = False,
) -> list[FileRecordOut]:
    """Возвращает список файлов с учётом прав доступа (студент не видит чужие отчёты)."""
    query = (
        select(FileRecord, User.full_name)
        .join(User, FileRecord.uploaded_by == User.id)
        .join(Subject, FileRecord.subject_id == Subject.id)
        .where(Subject.group_id == user.group_id)
    )

    if subject_id is not None:
        query = query.where(FileRecord.subject_id == subject_id)
    if task_id is not None:
        query = query.where(FileRecord.task_id == task_id)
    if student_task_id is not None:
        query = query.where(FileRecord.student_task_id == student_task_id)
    if materials_only:
        query = query.where(FileRecord.student_task_id.is_(None))

    query = query.order_by(FileRecord.created_at.desc())
    rows = db.execute(query).all()

    result: list[FileRecordOut] = []
    for rec, uploader_name in rows:
        # Чужие файлы отчётов видны только самому студенту и старосте
        if rec.student_task_id is not None and user.role != ROLE_STAROSTA and rec.uploaded_by != user.id:
            continue
        out = FileRecordOut.model_validate(rec)
        out.created_at = as_aware(rec.created_at)
        out.uploader_name = uploader_name
        result.append(out)
    return result


def get_file_for_download(
    db: Session,
    file_id: uuid.UUID,
    user: User,
    storage: BaseStorage | None = None,
) -> tuple[FileRecord, bytes]:
    """Проверяет права и возвращает метаданные файла вместе с его байтами."""
    rec = db.get(FileRecord, file_id)
    if rec is None:
        raise _error(status.HTTP_404_NOT_FOUND, "FILE_NOT_FOUND", "Файл не найден")

    subj = db.get(Subject, rec.subject_id) if rec.subject_id else None
    if subj is None or subj.group_id != user.group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "FILE_NOT_FOUND", "Файл не найден в вашей группе")

    if rec.student_task_id is not None and user.role != ROLE_STAROSTA and rec.uploaded_by != user.id:
        raise _error(status.HTTP_403_FORBIDDEN, "FORBIDDEN_FILE_ACCESS", "Нет доступа к чужому отчёту")

    store = storage or get_storage()
    try:
        payload = store.get_object(rec.storage_key)
    except FileNotFoundError as exc:
        raise _error(status.HTTP_404_NOT_FOUND, "FILE_BLOB_MISSING", "Файл отсутствует в хранилище") from exc
    return rec, payload


def delete_file(
    db: Session,
    file_id: uuid.UUID,
    user: User,
    storage: BaseStorage | None = None,
) -> dict:
    """Удаляет файл из хранилища и БД (владелец или староста)."""
    rec = db.get(FileRecord, file_id)
    if rec is None:
        raise _error(status.HTTP_404_NOT_FOUND, "FILE_NOT_FOUND", "Файл не найден")

    subj = db.get(Subject, rec.subject_id) if rec.subject_id else None
    if subj is None or subj.group_id != user.group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "FILE_NOT_FOUND", "Файл не найден в вашей группе")

    if user.role != ROLE_STAROSTA and rec.uploaded_by != user.id:
        raise _error(status.HTTP_403_FORBIDDEN, "FORBIDDEN_ROLE", "Удалить файл может только владелец или староста")

    store = storage or get_storage()
    store.delete_object(rec.storage_key)

    db.delete(rec)
    write_audit(
        db,
        action="FILE_DELETED",
        entity_type="file",
        entity_id=rec.id,
        actor_id=user.id,
        group_id=user.group_id,
        old_values={"filename": rec.original_filename},
    )
    db.commit()
    return {"message": "Файл удалён", "file_id": str(file_id)}
