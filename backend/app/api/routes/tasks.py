"""REST API эндпоинты для учебных заданий, дедлайнов и вариантов.

Реализует:
- Карточка 1: CRUD заданий
- Карточка 2: Каскадный приоритет дедлайнов и права редактирования
- Карточка 3: Распределение вариантов и правила ротации
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_active_member, require_starosta
from app.core.database import get_db
from app.models import User
from app.schemas.tasks import (
    PendingVerificationItem,
    PersonalDeadlineSet,
    ReassignVariantRequest,
    RedistributeVariantsRequest,
    StarostaVerifyRequest,
    StudentNotesUpdate,
    StudentStatusUpdate,
    StudentSubmitRequest,
    SubgroupDeadlineOut,
    SubgroupDeadlineSet,
    TaskCreate,
    TaskDetailOut,
    TaskErrorReportCreate,
    TaskErrorReportOut,
    TaskErrorReportResolve,
    TaskOut,
    TaskUpdate,
)
from app.services.tasks import (
    create_task,
    create_task_error_report,
    delete_task,
    distribute_variants_for_task,
    get_task_detail,
    get_task_or_404,
    list_pending_verifications,
    list_task_error_reports,
    list_tasks,
    reassign_student_variant,
    remove_personal_deadline,
    remove_subgroup_deadline,
    resolve_task_error_report,
    set_personal_deadline,
    set_subgroup_deadline,
    submit_student_task,
    update_student_notes,
    update_student_progress_status,
    update_task,
    verify_student_task,
)

router = APIRouter(prefix="/tasks", tags=["Задания, Дедлайны и Варианты"])


# =============================================================================
# 1. CRUD ЗАДАНИЙ (Карточка 1)
# =============================================================================

@router.post(
    "",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
    summary="Создать учебное задание (только староста)",
)
def create_new_task(
    payload: TaskCreate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> TaskOut:
    task = create_task(db, starosta, payload)
    detail = get_task_detail(db, task.id, starosta)
    return TaskOut.model_validate(detail)


@router.get(
    "",
    response_model=list[TaskOut],
    summary="Список заданий группы с вычислением эффективных дедлайнов",
)
def get_tasks_list(
    subject_id: uuid.UUID | None = Query(default=None, description="Фильтр по дисциплине"),
    work_type: str | None = Query(default=None, description="Фильтр по типу работы"),
    is_archived: bool | None = Query(default=False, description="Архивные задания"),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> list[TaskOut]:
    return list_tasks(
        db,
        current_user=user,
        subject_id=subject_id,
        work_type=work_type,
        is_archived=is_archived,
    )


@router.get(
    "/pending-verification",
    response_model=list[PendingVerificationItem],
    summary="Очередь работ, ожидающих подтверждения («Зачтено») старостой",
)
def get_pending_verifications_endpoint(
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> list[PendingVerificationItem]:
    return list_pending_verifications(db, starosta)


@router.get(
    "/error-reports",
    response_model=list[TaskErrorReportOut],
    summary="Список сообщений об ошибках в заданиях (только староста, п. 4.2.7 ТЗ)",
)
def get_error_reports_endpoint(
    status_filter: str | None = Query(default=None, alias="status", description="OPEN / RESOLVED"),
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> list[TaskErrorReportOut]:
    return list_task_error_reports(db, starosta, status_filter=status_filter)


@router.post(
    "/error-reports/{report_id}/resolve",
    response_model=TaskErrorReportOut,
    summary="Закрыть сообщение об ошибке в задании (только староста)",
)
def resolve_error_report_endpoint(
    report_id: uuid.UUID,
    payload: TaskErrorReportResolve,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> TaskErrorReportOut:
    return resolve_task_error_report(db, report_id, starosta, payload.resolution_comment)


@router.get(
    "/{task_id}",
    response_model=TaskDetailOut,
    summary="Детальная информация по заданию (включая дедлайны по подгруппам и студентам)",
)
def get_single_task_detail(
    task_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> TaskDetailOut:
    return get_task_detail(db, task_id, user)


@router.patch(
    "/{task_id}",
    response_model=TaskOut,
    summary="Обновить параметры задания и общий дедлайн (только староста)",
)
def update_existing_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> TaskOut:
    task = update_task(db, task_id, starosta, payload)
    detail = get_task_detail(db, task.id, starosta)
    return TaskOut.model_validate(detail)


@router.delete(
    "/{task_id}",
    summary="Удалить задание (только староста)",
)
def remove_task(
    task_id: uuid.UUID,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    return delete_task(db, task_id, starosta)


# =============================================================================
# 2. КАСКАДНЫЕ ДЕДЛАЙНЫ И ПРАВА РЕДАКТИРОВАНИЯ (Карточка 2)
# =============================================================================

@router.post(
    "/{task_id}/subgroup-deadlines",
    response_model=SubgroupDeadlineOut,
    summary="Установить дедлайн для подгруппы (только староста)",
)
def set_subgroup_deadline_endpoint(
    task_id: uuid.UUID,
    payload: SubgroupDeadlineSet,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> SubgroupDeadlineOut:
    std = set_subgroup_deadline(
        db,
        task_id=task_id,
        subgroup_id=payload.subgroup_id,
        deadline=payload.subgroup_deadline,
        reason=payload.reason,
        starosta=starosta,
    )
    return SubgroupDeadlineOut.model_validate(std)


@router.delete(
    "/{task_id}/subgroup-deadlines/{subgroup_id}",
    summary="Сбросить дедлайн подгруппы до общего (только староста)",
)
def remove_subgroup_deadline_endpoint(
    task_id: uuid.UUID,
    subgroup_id: uuid.UUID,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    return remove_subgroup_deadline(db, task_id, subgroup_id, starosta)


@router.post(
    "/{task_id}/personal-deadlines",
    summary="Установить персональный дедлайн студенту с обоснованием (только староста)",
)
def set_personal_deadline_endpoint(
    task_id: uuid.UUID,
    payload: PersonalDeadlineSet,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    st = set_personal_deadline(
        db,
        task_id=task_id,
        student_id=payload.student_id,
        deadline=payload.personal_deadline,
        reason=payload.reason,
        starosta=starosta,
    )
    return {
        "message": "Персональный дедлайн успешно установлен",
        "student_id": str(payload.student_id),
        "personal_deadline": st.personal_deadline.isoformat() if st.personal_deadline else None,
        "reason": st.personal_deadline_reason,
    }


@router.delete(
    "/{task_id}/personal-deadlines/{student_id}",
    summary="Сбросить персональный дедлайн студента (только староста)",
)
def remove_personal_deadline_endpoint(
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    return remove_personal_deadline(db, task_id, student_id, starosta)


@router.patch(
    "/{task_id}/my-notes",
    summary="Установить личное напоминание и заметку к заданию (доступно студенту)",
)
def update_my_notes_endpoint(
    task_id: uuid.UUID,
    payload: StudentNotesUpdate,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    st = update_student_notes(
        db,
        task_id=task_id,
        student=user,
        reminder_at=payload.student_reminder_at,
        personal_note=payload.student_personal_note,
    )
    return {
        "message": "Заметка и напоминание сохранены",
        "student_reminder_at": st.student_reminder_at.isoformat() if st.student_reminder_at else None,
        "student_personal_note": st.student_personal_note,
    }


@router.patch(
    "/{task_id}/my-status",
    summary="Сменить этап выполнения до сдачи (NOT_STARTED / IN_PROGRESS)",
)
def update_my_status_endpoint(
    task_id: uuid.UUID,
    payload: StudentStatusUpdate,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    st = update_student_progress_status(db, task_id, user, payload.status)
    return {"message": "Статус обновлён", "status": st.status}


@router.post(
    "/{task_id}/submit",
    summary="Отправить выполненное задание на проверку старосте (статус SUBMITTED)",
)
def submit_task_endpoint(
    task_id: uuid.UUID,
    payload: StudentSubmitRequest,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    st = submit_student_task(db, task_id, user, payload.submission_url)
    return {
        "message": "Работа успешно отправлена на проверку",
        "status": st.status,
        "submission_url": st.submission_url,
        "submitted_at": st.submitted_at.isoformat() if st.submitted_at else None,
    }


@router.post(
    "/{task_id}/students/{student_id}/verify",
    summary="Проверить работу студента: подтвердить (VERIFIED) или отклонить (REJECTED) (только староста)",
)
def verify_task_endpoint(
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    payload: StarostaVerifyRequest,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    st = verify_student_task(
        db,
        task_id=task_id,
        student_id=student_id,
        starosta=starosta,
        status_value=payload.status,
        score=payload.score,
        comment=payload.verification_comment,
    )
    return {
        "message": "Результат проверки сохранён",
        "status": st.status,
        "score": float(st.score) if st.score is not None else None,
        "verification_comment": st.verification_comment,
    }


# =============================================================================
# 3. РАСПРЕДЕЛЕНИЕ ВАРИАНТОВ И РОТАЦИЯ (Карточка 3)
# =============================================================================

@router.post(
    "/{task_id}/distribute-variants",
    summary="Запустить распределение вариантов по студентам группы (только староста)",
)
def distribute_variants_endpoint(
    task_id: uuid.UUID,
    payload: RedistributeVariantsRequest,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    task = get_task_or_404(db, task_id, starosta.group_id)
    updated = distribute_variants_for_task(
        db,
        task,
        force_override_locked=payload.force_override_locked,
        distribution_mode=payload.distribution_mode,
        variants_count=payload.variants_count,
    )
    return {
        "message": f"Варианты распределены. Обновлено карточек: {updated}",
        "distribution_mode": task.variant_distribution_mode,
        "variants_count": task.variants_count,
    }


@router.post(
    "/{task_id}/error-reports",
    response_model=TaskErrorReportOut,
    status_code=status.HTTP_201_CREATED,
    summary="Сообщить об ошибке в задании (п. 4.2.7 ТЗ)",
)
def create_error_report_endpoint(
    task_id: uuid.UUID,
    payload: TaskErrorReportCreate,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> TaskErrorReportOut:
    return create_task_error_report(db, task_id, user, payload.message)


@router.post(
    "/{task_id}/reassign-variant",
    summary="Вручную переназначить вариант студенту с фиксацией (только староста)",
)
def reassign_variant_endpoint(
    task_id: uuid.UUID,
    payload: ReassignVariantRequest,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    st = reassign_student_variant(
        db,
        task_id=task_id,
        student_id=payload.student_id,
        variant_number=payload.variant_number,
        starosta=starosta,
        lock_variant=payload.lock_variant,
    )
    return {
        "message": f"Студенту назначен вариант {st.variant_number}",
        "student_id": str(payload.student_id),
        "variant_number": st.variant_number,
        "variant_locked": st.variant_locked,
    }
