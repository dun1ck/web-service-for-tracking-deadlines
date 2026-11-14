"""REST API эндпоинты для учебных дисциплин (Карточка 1: CRUD дисциплин)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_active_member, require_starosta
from app.core.database import get_db
from app.models import User
from app.schemas.subjects import SubjectCreate, SubjectOut, SubjectUpdate
from app.services.subjects import (
    create_subject,
    delete_or_archive_subject,
    get_subject_or_404,
    list_subjects,
    update_subject,
)

router = APIRouter(prefix="/subjects", tags=["Учебные Дисциплины (CRUD)"])


@router.post(
    "",
    response_model=SubjectOut,
    status_code=status.HTTP_201_CREATED,
    summary="Создать учебную дисциплину (только староста)",
)
def create_new_subject(
    payload: SubjectCreate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> SubjectOut:
    subject = create_subject(db, starosta, payload)
    out = SubjectOut.model_validate(subject)
    out.active_tasks_count = 0
    return out


@router.get(
    "",
    response_model=list[SubjectOut],
    summary="Список дисциплин группы с подсчетом активных заданий",
)
def get_subjects_list(
    semester: int | None = Query(default=None, ge=1, le=12, description="Фильтр по семестру"),
    is_archived: bool | None = Query(default=False, description="Архивные дисциплины"),
    search: str | None = Query(default=None, description="Поиск по названию или аббревиатуре"),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> list[SubjectOut]:
    return list_subjects(
        db,
        group_id=user.group_id,
        semester=semester,
        is_archived=is_archived,
        search=search,
    )


@router.get(
    "/{subject_id}",
    response_model=SubjectOut,
    summary="Получить информацию о дисциплине",
)
def get_subject_detail(
    subject_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> SubjectOut:
    subject = get_subject_or_404(db, subject_id, user.group_id)
    return SubjectOut.model_validate(subject)


@router.patch(
    "/{subject_id}",
    response_model=SubjectOut,
    summary="Обновить параметры дисциплины (только староста)",
)
def update_existing_subject(
    subject_id: uuid.UUID,
    payload: SubjectUpdate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> SubjectOut:
    subject = update_subject(db, subject_id, starosta, payload)
    return SubjectOut.model_validate(subject)


@router.delete(
    "/{subject_id}",
    summary="Удалить или архивировать дисциплину (только староста)",
)
def remove_subject(
    subject_id: uuid.UUID,
    force: bool = Query(default=False, description="Принудительное каскадное удаление вместе с заданиями"),
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    return delete_or_archive_subject(db, subject_id, starosta, force_delete=force)
