"""REST API файлового хранилища с антивирусной проверкой архивов (п. 4.11 ТЗ)."""

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_active_member
from app.core.database import get_db
from app.models import User
from app.schemas.files import FileRecordOut
from app.services.files import delete_file, get_file_for_download, list_files, upload_file

router = APIRouter(prefix="/files", tags=["Файлы и Аналитика"])


@router.post(
    "/upload",
    response_model=FileRecordOut,
    status_code=status.HTTP_201_CREATED,
    summary="Загрузить файл (методичка или отчёт) с антивирусной проверкой и инспекцией архивов",
)
async def upload_file_endpoint(
    file: UploadFile = File(...),
    subject_id: uuid.UUID | None = Form(default=None),
    task_id: uuid.UUID | None = Form(default=None),
    as_submission: bool = Form(default=False),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> FileRecordOut:
    data = await file.read()
    return upload_file(
        db,
        user=user,
        filename=file.filename or "file",
        content_type=file.content_type,
        data=data,
        subject_id=subject_id,
        task_id=task_id,
        as_submission=as_submission,
    )


@router.get(
    "",
    response_model=list[FileRecordOut],
    summary="Список файлов предмета, задания или отчёта студента",
)
def list_files_endpoint(
    subject_id: uuid.UUID | None = Query(default=None),
    task_id: uuid.UUID | None = Query(default=None),
    student_task_id: uuid.UUID | None = Query(default=None),
    materials_only: bool = Query(default=False, description="Только методические материалы (без отчётов студентов)"),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> list[FileRecordOut]:
    return list_files(
        db,
        user=user,
        subject_id=subject_id,
        task_id=task_id,
        student_task_id=student_task_id,
        materials_only=materials_only,
    )


@router.get(
    "/{file_id}/download",
    summary="Скачать файл из хранилища",
)
def download_file_endpoint(
    file_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> Response:
    rec, payload = get_file_for_download(db, file_id, user)
    encoded_name = quote(rec.original_filename)
    return Response(
        content=payload,
        media_type=rec.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )


@router.delete(
    "/{file_id}",
    summary="Удалить файл (владелец или староста)",
)
def delete_file_endpoint(
    file_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    return delete_file(db, file_id, user)
