"""Сервисный слой для учебных дисциплин (Карточка 1: CRUD дисциплин)."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Subject, Task, User
from app.schemas.subjects import ASSESSMENT_TYPES, SubjectCreate, SubjectOut, SubjectUpdate
from app.services.audit import write_audit


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def create_subject(db: Session, starosta: User, data: SubjectCreate) -> Subject:
    """Создание учебной дисциплины старостой группы."""
    if starosta.group_id is None:
        raise _error(status.HTTP_400_BAD_REQUEST, "NO_GROUP", "Пользователь не привязан к учебной группе")

    if data.assessment_type not in ASSESSMENT_TYPES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_ASSESSMENT_TYPE",
            f"Недопустимая форма контроля. Допустимые: {', '.join(sorted(ASSESSMENT_TYPES))}",
        )

    # Проверка уникальности в рамках группы и семестра
    existing = db.scalar(
        select(Subject.id).where(
            Subject.group_id == starosta.group_id,
            Subject.name == data.name.strip(),
            Subject.semester == data.semester,
        )
    )
    if existing:
        raise _error(
            status.HTTP_409_CONFLICT,
            "SUBJECT_EXISTS",
            f"Дисциплина «{data.name}» для {data.semester} семестра уже создана",
        )

    subject = Subject(
        group_id=starosta.group_id,
        name=data.name.strip(),
        short_name=data.short_name.strip().upper(),
        semester=data.semester,
        teacher_full_name=data.teacher_full_name.strip() if data.teacher_full_name else None,
        teacher_email=str(data.teacher_email).strip().lower() if data.teacher_email else None,
        teacher_consultation_info=data.teacher_consultation_info.strip() if data.teacher_consultation_info else None,
        external_course_url=data.external_course_url.strip() if data.external_course_url else None,
        assessment_type=data.assessment_type,
        is_archived=False,
        created_by=starosta.id,
    )
    db.add(subject)
    db.flush()

    write_audit(
        db,
        action="SUBJECT_CREATED",
        entity_type="subject",
        entity_id=subject.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"name": subject.name, "semester": subject.semester},
    )
    db.commit()
    db.refresh(subject)
    return subject


def list_subjects(
    db: Session,
    group_id: uuid.UUID,
    semester: int | None = None,
    is_archived: bool | None = False,
    search: str | None = None,
) -> list[SubjectOut]:
    """Список дисциплин группы с подсчётом числа активных заданий."""
    # Подсчет активных заданий
    tasks_subquery = (
        select(Task.subject_id, func.count(Task.id).label("task_count"))
        .where(Task.is_archived.is_(False))
        .group_by(Task.subject_id)
        .subquery()
    )

    query = (
        select(Subject, func.coalesce(tasks_subquery.c.task_count, 0).label("task_count"))
        .outerjoin(tasks_subquery, Subject.id == tasks_subquery.c.subject_id)
        .where(Subject.group_id == group_id)
    )

    if semester is not None:
        query = query.where(Subject.semester == semester)
    if is_archived is not None:
        query = query.where(Subject.is_archived == is_archived)
    if search:
        search_filter = f"%{search.strip()}%"
        query = query.where(Subject.name.ilike(search_filter) | Subject.short_name.ilike(search_filter))

    query = query.order_by(Subject.semester, Subject.name)
    results = db.execute(query).all()

    out_list = []
    for subject, task_count in results:
        out = SubjectOut.model_validate(subject)
        out.active_tasks_count = task_count
        out_list.append(out)
    return out_list


def get_subject_or_404(db: Session, subject_id: uuid.UUID, group_id: uuid.UUID) -> Subject:
    """Получить дисциплину с проверкой принадлежности к группе."""
    subject = db.get(Subject, subject_id)
    if subject is None or subject.group_id != group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "SUBJECT_NOT_FOUND", "Дисциплина не найдена в вашей группе")
    return subject


def update_subject(
    db: Session,
    subject_id: uuid.UUID,
    starosta: User,
    data: SubjectUpdate,
) -> Subject:
    """Обновление дисциплины старостой."""
    subject = get_subject_or_404(db, subject_id, starosta.group_id)

    if data.assessment_type and data.assessment_type not in ASSESSMENT_TYPES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_ASSESSMENT_TYPE",
            f"Недопустимая форма контроля. Допустимые: {', '.join(sorted(ASSESSMENT_TYPES))}",
        )

    # Проверка на конфликт уникальности имени/семестра при изменении
    new_name = data.name.strip() if data.name is not None else subject.name
    new_sem = data.semester if data.semester is not None else subject.semester
    if (new_name != subject.name or new_sem != subject.semester):
        conflict = db.scalar(
            select(Subject.id).where(
                Subject.group_id == starosta.group_id,
                Subject.name == new_name,
                Subject.semester == new_sem,
                Subject.id != subject.id,
            )
        )
        if conflict:
            raise _error(
                status.HTTP_409_CONFLICT,
                "SUBJECT_EXISTS",
                f"Дисциплина «{new_name}» для {new_sem} семестра уже существует",
            )

    old_vals = {"name": subject.name, "semester": subject.semester, "is_archived": subject.is_archived}
    update_dict = data.model_dump(exclude_unset=True)

    for field, val in update_dict.items():
        if field == "short_name" and val:
            val = val.strip().upper()
        elif isinstance(val, str):
            val = val.strip()
        setattr(subject, field, val)

    write_audit(
        db,
        action="SUBJECT_UPDATED",
        entity_type="subject",
        entity_id=subject.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        old_values=old_vals,
        new_values=update_dict,
    )
    db.commit()
    db.refresh(subject)
    return subject


def delete_or_archive_subject(
    db: Session,
    subject_id: uuid.UUID,
    starosta: User,
    force_delete: bool = False,
) -> dict:
    """Удаление или архивация дисциплины."""
    subject = get_subject_or_404(db, subject_id, starosta.group_id)

    tasks_count = db.scalar(
        select(func.count(Task.id)).where(Task.subject_id == subject.id)
    ) or 0

    if tasks_count > 0 and not force_delete:
        subject.is_archived = True
        write_audit(
            db,
            action="SUBJECT_ARCHIVED",
            entity_type="subject",
            entity_id=subject.id,
            actor_id=starosta.id,
            group_id=starosta.group_id,
        )
        db.commit()
        return {"action": "archived", "message": f"Дисциплина архивирована (содержит {tasks_count} заданий)"}

    # Иначе полное удаление
    db.delete(subject)
    write_audit(
        db,
        action="SUBJECT_DELETED",
        entity_type="subject",
        entity_id=subject.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
    )
    db.commit()
    return {"action": "deleted", "message": "Дисциплина успешно удалена"}
