"""Сервисный слой для учебных заданий, дедлайнов и распределения вариантов.

Реализует:
- Карточка 1: CRUD заданий
- Карточка 2: Каскадный приоритет дедлайнов (Personal -> Subgroup -> Common) и права их редактирования
- Карточка 3: Распределение вариантов (BY_ROSTER, RANDOM, MANUAL) и правила ротации
"""

import random
import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutils import as_aware, utcnow
from app.models import (
    StudentTask,
    Subgroup,
    SubgroupTaskDeadline,
    Subject,
    Task,
    TaskErrorReport,
    User,
)
from app.schemas.tasks import (
    DISTRIBUTION_MODES,
    TASK_STATUSES,
    WORK_TYPES,
    PendingVerificationItem,
    StudentTaskOut,
    SubgroupDeadlineOut,
    TaskCreate,
    TaskDetailOut,
    TaskErrorReportOut,
    TaskOut,
    TaskUpdate,
)
from app.services.audit import write_audit
from app.services.notifications import create_notification


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


# =============================================================================
# 1. КАСКАДНЫЙ РАСЧЁТ ДЕДЛАЙНОВ (Карточка 2, п. 4.2.5 ТЗ)
# =============================================================================

def calculate_cascade_metrics(
    task: Task,
    student_task: StudentTask | None = None,
    subgroup_deadline_dt: datetime | None = None,
) -> dict:
    """Каскадный расчет эффективного дедлайна.

    Приоритеты:
    1. Персональный дедлайн (StudentTask.personal_deadline) — наивысший
    2. Дедлайн подгруппы (SubgroupTaskDeadline.subgroup_deadline) — средний
    3. Общий дедлайн группы (Task.common_deadline) — базовый
    """
    if student_task and student_task.personal_deadline:
        chosen_deadline = as_aware(student_task.personal_deadline)
        source = "PERSONAL"
    elif subgroup_deadline_dt:
        chosen_deadline = as_aware(subgroup_deadline_dt)
        source = "SUBGROUP"
    else:
        chosen_deadline = as_aware(task.common_deadline)
        source = "COMMON"

    now = utcnow()
    diff = chosen_deadline - now
    total_seconds = diff.total_seconds()
    is_overdue = total_seconds < 0

    days_remaining = round(total_seconds / 86400, 2)
    hours_remaining = round(total_seconds / 3600, 1)

    if is_overdue or total_seconds <= 86400:
        urgency_level = "CRITICAL"
    elif total_seconds <= 3 * 86400:
        urgency_level = "HIGH"
    elif total_seconds <= 7 * 86400:
        urgency_level = "NORMAL"
    else:
        urgency_level = "LOW"

    return {
        "effective_deadline": chosen_deadline,
        "deadline_source": source,
        "days_remaining": days_remaining,
        "hours_remaining": hours_remaining,
        "is_overdue": is_overdue,
        "urgency_level": urgency_level,
    }


# =============================================================================
# 2. АЛГОРИТМЫ РАСПРЕДЕЛЕНИЯ ВАРИАНТОВ (Карточка 3, п. 4.2.4 ТЗ)
# =============================================================================

def compute_assigned_variant(
    task: Task,
    student: User,
    student_index: int,
    total_students: int,
    seed: int | None = None,
) -> int:
    """Вычисляет номер варианта (1..variants_count) для студента по выбранному режиму."""
    if task.variants_count <= 1:
        return 1

    mode = task.variant_distribution_mode

    if mode == "BY_ROSTER":
        # По номеру в журнале, fallback на порядковый номер в списке
        roster_num = student.roster_number if student.roster_number else (student_index + 1)
        return ((roster_num - 1) % task.variants_count) + 1

    if mode == "RANDOM":
        # Детерминированное псевдослучайное распределение с сидом задачи
        effective_seed = seed or task.random_seed or 42
        rng = random.Random(effective_seed)
        # Формируем пул вариантов с равномерным распределением
        base_pool = [v for v in range(1, task.variants_count + 1)]
        repeats = (total_students // task.variants_count) + 1
        full_pool = (base_pool * repeats)[: max(total_students, len(base_pool))]
        rng.shuffle(full_pool)
        return full_pool[student_index % len(full_pool)]

    # MANUAL
    return 1


def distribute_variants_for_task(
    db: Session,
    task: Task,
    *,
    force_override_locked: bool = False,
    distribution_mode: str | None = None,
    variants_count: int | None = None,
) -> int:
    """Распределяет варианты по всем активным студентам группы задания.

    Учитывает правила ротации:
    - Зафиксированные варианты (variant_locked=True) сохраняются, если не передан force_override_locked.
    - Сданные и проверенные работы защищены от непреднамеренного сброса варианта.
    """
    subject = db.get(Subject, task.subject_id)
    if not subject:
        return 0

    if distribution_mode:
        task.variant_distribution_mode = distribution_mode
    if variants_count:
        task.variants_count = variants_count

    if task.variant_distribution_mode == "RANDOM" and not task.random_seed:
        task.random_seed = random.randint(100000, 999999)

    # Список активных студентов группы
    students = list(
        db.scalars(
            select(User)
            .where(
                User.group_id == subject.group_id,
                User.role == "STUDENT",
                User.membership_status == "ACTIVE",
            )
            .order_by(User.roster_number.nulls_last(), User.full_name)
        )
    )

    if not students:
        return 0

    # Существующие записи StudentTask
    existing_tasks = {
        st.student_id: st
        for st in db.scalars(select(StudentTask).where(StudentTask.task_id == task.id))
    }

    updated_count = 0
    total = len(students)

    for idx, student in enumerate(students):
        st = existing_tasks.get(student.id)

        # Вычисляем новый вариант
        new_variant = compute_assigned_variant(task, student, idx, total, seed=task.random_seed)

        if st is None:
            # Создаем новую запись
            st = StudentTask(
                task_id=task.id,
                student_id=student.id,
                variant_number=new_variant,
                variant_locked=True,
                status="NOT_STARTED",
            )
            db.add(st)
            updated_count += 1
        else:
            # Правило ротации: заблокированный вариант не меняется, если не force
            cannot_override = st.variant_locked and not force_override_locked
            is_submitted_or_verified = st.status in ("SUBMITTED", "VERIFIED")

            if cannot_override or (is_submitted_or_verified and not force_override_locked):
                continue

            if st.variant_number != new_variant:
                st.variant_number = new_variant
                updated_count += 1

    db.commit()
    return updated_count


def sync_tasks_for_new_student(db: Session, student: User) -> int:
    """Автоматически создает карточки StudentTask для нового подтвержденного студента группы.

    Вызывается при подтверждении студента старостой (approve_member).
    """
    if student.group_id is None:
        return 0

    # Все активные задания группы студента
    tasks = list(
        db.scalars(
            select(Task)
            .join(Subject, Task.subject_id == Subject.id)
            .where(
                Subject.group_id == student.group_id,
                Task.is_archived.is_(False),
                Subject.is_archived.is_(False),
            )
        )
    )

    created_count = 0
    for task in tasks:
        exists = db.scalar(
            select(StudentTask.id).where(
                StudentTask.task_id == task.id, StudentTask.student_id == student.id
            )
        )
        if not exists:
            # Назначаем вариант
            if task.variant_distribution_mode == "BY_ROSTER" and student.roster_number:
                v = ((student.roster_number - 1) % task.variants_count) + 1
            elif task.variant_distribution_mode == "RANDOM":
                seed = (task.random_seed or 42) + (student.roster_number or 1)
                v = (random.Random(seed).randint(0, task.variants_count - 1)) + 1
            else:
                v = 1

            st = StudentTask(
                task_id=task.id,
                student_id=student.id,
                variant_number=v,
                variant_locked=True,
                status="NOT_STARTED",
            )
            db.add(st)
            created_count += 1

    if created_count > 0:
        db.commit()
    return created_count


# =============================================================================
# 3. CRUD ЗАДАНИЙ (Карточка 1)
# =============================================================================

def create_task(db: Session, starosta: User, data: TaskCreate) -> Task:
    """Создание учебного задания старостой группы."""
    subject = db.get(Subject, data.subject_id)
    if subject is None or subject.group_id != starosta.group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "SUBJECT_NOT_FOUND", "Дисциплина не найдена в вашей группе")

    if data.work_type not in WORK_TYPES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_WORK_TYPE",
            f"Недопустимый тип работы. Допустимые: {', '.join(sorted(WORK_TYPES))}",
        )

    if data.variant_distribution_mode not in DISTRIBUTION_MODES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_DISTRIBUTION_MODE",
            f"Недопустимый режим вариантов. Допустимые: {', '.join(sorted(DISTRIBUTION_MODES))}",
        )

    deadline = as_aware(data.common_deadline)
    seed = data.random_seed or (random.randint(100000, 999999) if data.variant_distribution_mode == "RANDOM" else None)

    task = Task(
        subject_id=subject.id,
        title=data.title.strip(),
        work_type=data.work_type,
        description=data.description.strip() if data.description else None,
        grading_criteria=data.grading_criteria.strip() if data.grading_criteria else None,
        external_links=data.external_links.strip() if data.external_links else None,
        common_deadline=deadline,
        variants_count=data.variants_count,
        variant_distribution_mode=data.variant_distribution_mode,
        random_seed=seed,
        max_score=data.max_score,
        is_archived=False,
        created_by=starosta.id,
    )
    db.add(task)
    db.flush()

    # Автораспределение вариантов студентам группы
    if data.auto_distribute_variants:
        distribute_variants_for_task(db, task)

    write_audit(
        db,
        action="TASK_CREATED",
        entity_type="task",
        entity_id=task.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"title": task.title, "deadline": deadline.isoformat()},
    )
    db.commit()
    db.refresh(task)
    return task


def get_task_or_404(db: Session, task_id: uuid.UUID, group_id: uuid.UUID) -> Task:
    task = db.scalar(
        select(Task)
        .join(Subject, Task.subject_id == Subject.id)
        .where(Task.id == task_id, Subject.group_id == group_id)
    )
    if task is None:
        raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено в вашей группе")
    return task


def list_tasks(
    db: Session,
    current_user: User,
    subject_id: uuid.UUID | None = None,
    work_type: str | None = None,
    is_archived: bool | None = False,
) -> list[TaskOut]:
    """Список заданий группы с вычислением персонального статуса и эффективного дедлайна."""
    query = (
        select(Task, Subject.name.label("subj_name"), Subject.short_name.label("subj_short"))
        .join(Subject, Task.subject_id == Subject.id)
        .where(Subject.group_id == current_user.group_id)
    )
    if subject_id:
        query = query.where(Task.subject_id == subject_id)
    if work_type:
        query = query.where(Task.work_type == work_type)
    if is_archived is not None:
        query = query.where(Task.is_archived == is_archived)

    query = query.order_by(Task.common_deadline.asc())
    task_rows = db.execute(query).all()

    if not task_rows:
        return []

    task_ids = [row[0].id for row in task_rows]

    # Подгрупповой дедлайн для подгруппы текущего пользователя
    subgroup_deadlines_map = {}
    if current_user.subgroup_id:
        std_rows = db.execute(
            select(SubgroupTaskDeadline.task_id, SubgroupTaskDeadline.subgroup_deadline)
            .where(
                SubgroupTaskDeadline.task_id.in_(task_ids),
                SubgroupTaskDeadline.subgroup_id == current_user.subgroup_id,
            )
        ).all()
        subgroup_deadlines_map = {row.task_id: row.subgroup_deadline for row in std_rows}

    # Персональные карточки студента
    student_tasks_map = {}
    if current_user.role == "STUDENT":
        st_rows = db.scalars(
            select(StudentTask).where(
                StudentTask.task_id.in_(task_ids),
                StudentTask.student_id == current_user.id,
            )
        ).all()
        student_tasks_map = {st.task_id: st for st in st_rows}

    result = []
    for task, subj_name, subj_short in task_rows:
        st = student_tasks_map.get(task.id)
        subgroup_dl = subgroup_deadlines_map.get(task.id)

        metrics = calculate_cascade_metrics(task, st, subgroup_dl)

        my_task_out = None
        if st is not None:
            my_task_out = StudentTaskOut(
                id=st.id,
                task_id=st.task_id,
                student_id=st.student_id,
                student_full_name=current_user.full_name,
                roster_number=current_user.roster_number,
                subgroup_number=None,
                variant_number=st.variant_number,
                variant_locked=st.variant_locked,
                status=st.status,
                effective_deadline=metrics["effective_deadline"],
                deadline_source=metrics["deadline_source"],
                days_remaining=metrics["days_remaining"],
                hours_remaining=metrics["hours_remaining"],
                is_overdue=metrics["is_overdue"],
                urgency_level=metrics["urgency_level"],
                personal_deadline=st.personal_deadline,
                personal_deadline_reason=st.personal_deadline_reason,
                student_reminder_at=st.student_reminder_at,
                student_personal_note=st.student_personal_note,
                submission_url=st.submission_url,
                submitted_at=st.submitted_at,
                score=st.score,
                verified_at=st.verified_at,
                verification_comment=st.verification_comment,
            )

        t_out = TaskOut(
            id=task.id,
            subject_id=task.subject_id,
            subject_name=subj_name,
            subject_short_name=subj_short,
            title=task.title,
            work_type=task.work_type,
            common_deadline=as_aware(task.common_deadline),
            variants_count=task.variants_count,
            variant_distribution_mode=task.variant_distribution_mode,
            max_score=task.max_score,
            is_archived=task.is_archived,
            created_by=task.created_by,
            created_at=as_aware(task.created_at),
            updated_at=as_aware(task.updated_at),
            effective_deadline=metrics["effective_deadline"],
            urgency_level=metrics["urgency_level"],
            is_overdue=metrics["is_overdue"],
            my_task=my_task_out,
        )
        result.append(t_out)

    return result


def get_task_detail(db: Session, task_id: uuid.UUID, current_user: User) -> TaskDetailOut:
    """Детальная информация по заданию с подгрупповыми дедлайнами и списками студентов (для старосты)."""
    task = get_task_or_404(db, task_id, current_user.group_id)
    subject = db.get(Subject, task.subject_id)

    # Дедлайны по подгруппам
    std_rows = db.execute(
        select(SubgroupTaskDeadline, Subgroup.subgroup_number)
        .join(Subgroup, SubgroupTaskDeadline.subgroup_id == Subgroup.id)
        .where(SubgroupTaskDeadline.task_id == task.id)
        .order_by(Subgroup.subgroup_number)
    ).all()

    subgroup_deadlines = []
    subgroup_dl_map = {}
    for std, num in std_rows:
        subgroup_dl_map[std.subgroup_id] = std.subgroup_deadline
        subgroup_deadlines.append(
            SubgroupDeadlineOut(
                id=std.id,
                task_id=std.task_id,
                subgroup_id=std.subgroup_id,
                subgroup_number=num,
                subgroup_deadline=as_aware(std.subgroup_deadline),
                reason=std.reason,
                updated_at=as_aware(std.updated_at),
            )
        )

    # Карточки всех студентов (для старосты) или личная карточка
    st_rows = db.execute(
        select(StudentTask, User.full_name, User.roster_number, User.subgroup_id)
        .join(User, StudentTask.student_id == User.id)
        .where(StudentTask.task_id == task.id)
        .order_by(User.roster_number.nulls_last(), User.full_name)
    ).all()

    # Маппинг подгрупп в номера
    sg_nums = {
        s.id: s.subgroup_number
        for s in db.scalars(select(Subgroup).where(Subgroup.group_id == current_user.group_id))
    }

    status_summary = {st: 0 for st in TASK_STATUSES}
    student_tasks = []
    my_task = None

    for st, full_name, roster_num, user_sg_id in st_rows:
        status_summary[st.status] = status_summary.get(st.status, 0) + 1
        sg_num = sg_nums.get(user_sg_id)
        sg_dl = subgroup_dl_map.get(user_sg_id)

        metrics = calculate_cascade_metrics(task, st, sg_dl)

        st_out = StudentTaskOut(
            id=st.id,
            task_id=st.task_id,
            student_id=st.student_id,
            student_full_name=full_name,
            roster_number=roster_num,
            subgroup_number=sg_num,
            variant_number=st.variant_number,
            variant_locked=st.variant_locked,
            status=st.status,
            effective_deadline=metrics["effective_deadline"],
            deadline_source=metrics["deadline_source"],
            days_remaining=metrics["days_remaining"],
            hours_remaining=metrics["hours_remaining"],
            is_overdue=metrics["is_overdue"],
            urgency_level=metrics["urgency_level"],
            personal_deadline=st.personal_deadline,
            personal_deadline_reason=st.personal_deadline_reason,
            student_reminder_at=st.student_reminder_at,
            student_personal_note=st.student_personal_note,
            submission_url=st.submission_url,
            submitted_at=st.submitted_at,
            score=st.score,
            verified_at=st.verified_at,
            verification_comment=st.verification_comment,
        )

        if st.student_id == current_user.id:
            my_task = st_out
        student_tasks.append(st_out)

    user_metrics = calculate_cascade_metrics(
        task,
        my_task,
        subgroup_dl_map.get(current_user.subgroup_id) if current_user.subgroup_id else None,
    )

    return TaskDetailOut(
        id=task.id,
        subject_id=task.subject_id,
        subject_name=subject.name if subject else None,
        subject_short_name=subject.short_name if subject else None,
        title=task.title,
        work_type=task.work_type,
        description=task.description,
        grading_criteria=task.grading_criteria,
        external_links=task.external_links,
        common_deadline=as_aware(task.common_deadline),
        variants_count=task.variants_count,
        variant_distribution_mode=task.variant_distribution_mode,
        max_score=task.max_score,
        is_archived=task.is_archived,
        created_by=task.created_by,
        created_at=as_aware(task.created_at),
        updated_at=as_aware(task.updated_at),
        effective_deadline=user_metrics["effective_deadline"],
        urgency_level=user_metrics["urgency_level"],
        is_overdue=user_metrics["is_overdue"],
        my_task=my_task,
        subgroup_deadlines=subgroup_deadlines,
        status_summary=status_summary,
        student_tasks=student_tasks if current_user.role == "STAROSTA" else None,
    )


def update_task(db: Session, task_id: uuid.UUID, starosta: User, data: TaskUpdate) -> Task:
    """Обновление параметров задания старостой."""
    task = get_task_or_404(db, task_id, starosta.group_id)

    if data.work_type and data.work_type not in WORK_TYPES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_WORK_TYPE",
            f"Недопустимый тип работы. Допустимые: {', '.join(sorted(WORK_TYPES))}",
        )

    if data.variant_distribution_mode and data.variant_distribution_mode not in DISTRIBUTION_MODES:
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_DISTRIBUTION_MODE",
            f"Недопустимый режим вариантов. Допустимые: {', '.join(sorted(DISTRIBUTION_MODES))}",
        )

    old_vals = {"title": task.title, "deadline": str(task.common_deadline), "variants": task.variants_count}
    update_dict = data.model_dump(exclude_unset=True)

    variants_changed = False
    for field, val in update_dict.items():
        if field == "common_deadline" and val:
            val = as_aware(val)
        if field in ("variants_count", "variant_distribution_mode") and val != getattr(task, field):
            variants_changed = True
        setattr(task, field, val)

    task.updated_at = utcnow()

    # При изменении числа вариантов перепроверяем распределение
    if variants_changed:
        distribute_variants_for_task(db, task)

    write_audit(
        db,
        action="TASK_UPDATED",
        entity_type="task",
        entity_id=task.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        old_values=old_vals,
        new_values=update_dict,
    )
    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, task_id: uuid.UUID, starosta: User) -> dict:
    """Удаление задания."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    db.delete(task)
    write_audit(
        db,
        action="TASK_DELETED",
        entity_type="task",
        entity_id=task.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
    )
    db.commit()
    return {"message": "Задание успешно удалено"}


# =============================================================================
# 4. УПРАВЛЕНИЕ ДЕДЛАЙНАМИ И ПРАВАМИ (Карточка 2)
# =============================================================================

def set_subgroup_deadline(
    db: Session,
    task_id: uuid.UUID,
    subgroup_id: uuid.UUID,
    deadline: datetime,
    reason: str | None,
    starosta: User,
) -> SubgroupTaskDeadline:
    """Установка или обновление дедлайна подгруппы (только староста)."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    subgroup = db.get(Subgroup, subgroup_id)
    if not subgroup or subgroup.group_id != starosta.group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "SUBGROUP_NOT_FOUND", "Подгруппа не найдена в вашей группе")

    sub_deadline = as_aware(deadline)
    std = db.scalar(
        select(SubgroupTaskDeadline).where(
            SubgroupTaskDeadline.task_id == task.id,
            SubgroupTaskDeadline.subgroup_id == subgroup.id,
        )
    )
    if std is None:
        std = SubgroupTaskDeadline(
            task_id=task.id,
            subgroup_id=subgroup.id,
            subgroup_deadline=sub_deadline,
            reason=reason.strip() if reason else None,
            updated_by=starosta.id,
        )
        db.add(std)
    else:
        std.subgroup_deadline = sub_deadline
        std.reason = reason.strip() if reason else None
        std.updated_by = starosta.id
        std.updated_at = utcnow()

    write_audit(
        db,
        action="SUBGROUP_DEADLINE_SET",
        entity_type="subgroup_task_deadline",
        entity_id=std.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"task_id": str(task.id), "subgroup_id": str(subgroup.id), "deadline": sub_deadline.isoformat()},
    )
    db.commit()
    db.refresh(std)
    return std


def remove_subgroup_deadline(
    db: Session,
    task_id: uuid.UUID,
    subgroup_id: uuid.UUID,
    starosta: User,
) -> dict:
    """Сброс дедлайна подгруппы до общего дедлайна группы (только староста)."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    std = db.scalar(
        select(SubgroupTaskDeadline).where(
            SubgroupTaskDeadline.task_id == task.id,
            SubgroupTaskDeadline.subgroup_id == subgroup_id,
        )
    )
    if std:
        db.delete(std)
        write_audit(
            db,
            action="SUBGROUP_DEADLINE_REMOVED",
            entity_type="subgroup_task_deadline",
            entity_id=std.id,
            actor_id=starosta.id,
            group_id=starosta.group_id,
        )
        db.commit()
    return {"message": "Дедлайн подгруппы сброшен до общего"}


def set_personal_deadline(
    db: Session,
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    deadline: datetime,
    reason: str,
    starosta: User,
) -> StudentTask:
    """Установка персонального дедлайна студента по уважительной причине (только староста)."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    student = db.get(User, student_id)
    if not student or student.group_id != starosta.group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "STUDENT_NOT_FOUND", "Студент не найден в вашей группе")

    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task.id,
            StudentTask.student_id == student.id,
        )
    )
    if st is None:
        st = StudentTask(
            task_id=task.id,
            student_id=student.id,
            variant_number=1,
            variant_locked=True,
            status="NOT_STARTED",
        )
        db.add(st)

    st.personal_deadline = as_aware(deadline)
    st.personal_deadline_reason = reason.strip()
    st.updated_at = utcnow()

    write_audit(
        db,
        action="PERSONAL_DEADLINE_SET",
        entity_type="student_task",
        entity_id=st.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"student_id": str(student.id), "deadline": st.personal_deadline.isoformat(), "reason": reason},
    )
    db.commit()
    db.refresh(st)
    return st


def remove_personal_deadline(
    db: Session,
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    starosta: User,
) -> dict:
    """Сброс персонального дедлайна студента до подгруппового/общего."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task.id,
            StudentTask.student_id == student_id,
        )
    )
    if st and st.personal_deadline:
        st.personal_deadline = None
        st.personal_deadline_reason = None
        st.updated_at = utcnow()
        write_audit(
            db,
            action="PERSONAL_DEADLINE_REMOVED",
            entity_type="student_task",
            entity_id=st.id,
            actor_id=starosta.id,
            group_id=starosta.group_id,
        )
        db.commit()
    return {"message": "Персональный дедлайн сброшен"}


# =============================================================================
# 5. ДЕЙСТВИЯ СТУДЕНТА И ПРОВЕРКА СТАРОСТОЙ (Карточка 2)
# =============================================================================

def update_student_notes(
    db: Session,
    task_id: uuid.UUID,
    student: User,
    reminder_at: datetime | None,
    personal_note: str | None,
) -> StudentTask:
    """Студент может установить себе личное напоминание и заметку (дедлайн менять не может)."""
    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task_id,
            StudentTask.student_id == student.id,
        )
    )
    if st is None:
        raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено")

    if reminder_at:
        st.student_reminder_at = as_aware(reminder_at)
    else:
        st.student_reminder_at = None

    st.student_personal_note = personal_note.strip() if personal_note else None
    st.updated_at = utcnow()
    db.commit()
    db.refresh(st)
    return st


def submit_student_task(
    db: Session,
    task_id: uuid.UUID,
    student: User,
    submission_url: str,
) -> StudentTask:
    """Студент отправляет работу на проверку (Этап 1: статус SUBMITTED)."""
    task = get_task_or_404(db, task_id, student.group_id)
    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task_id,
            StudentTask.student_id == student.id,
        )
    )
    if st is None:
        raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено")

    st.submission_url = submission_url.strip()
    st.submitted_at = utcnow()
    st.status = "SUBMITTED"
    st.updated_at = utcnow()

    # Уведомляем старосту группы о сдаче работы на верификацию
    starostas = list(
        db.scalars(
            select(User).where(
                User.group_id == student.group_id,
                User.role == "STAROSTA",
                User.membership_status == "ACTIVE",
            )
        ).all()
    )
    for starosta in starostas:
        if starosta.id != student.id:
            create_notification(
                db,
                recipient_id=starosta.id,
                notification_type="TASK_SUBMITTED",
                title=f"Работа на проверку: {task.title}",
                body=f"Студент {student.full_name} отправил работу на верификацию.",
                related_task_id=task.id,
            )

    write_audit(
        db,
        action="TASK_SUBMITTED",
        entity_type="student_task",
        entity_id=st.id,
        actor_id=student.id,
        group_id=student.group_id,
        new_values={"submission_url": st.submission_url},
    )
    db.commit()
    db.refresh(st)
    return st


def update_student_progress_status(
    db: Session,
    task_id: uuid.UUID,
    student: User,
    status_value: str,
) -> StudentTask:
    """Студент меняет этап работы до верификации: NOT_STARTED <-> IN_PROGRESS (или отзывает SUBMITTED)."""
    if status_value not in ("NOT_STARTED", "IN_PROGRESS"):
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_STAGE_STATUS",
            "Студент может установить только NOT_STARTED или IN_PROGRESS",
        )
    get_task_or_404(db, task_id, student.group_id)
    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task_id,
            StudentTask.student_id == student.id,
        )
    )
    if st is None:
        raise _error(status.HTTP_404_NOT_FOUND, "TASK_NOT_FOUND", "Задание не найдено")
    if st.status == "VERIFIED":
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "ALREADY_VERIFIED",
            "Работа уже зачтена старостой — статус нельзя изменить",
        )

    st.status = status_value
    st.updated_at = utcnow()
    db.commit()
    db.refresh(st)
    return st


def list_pending_verifications(db: Session, starosta: User) -> list[PendingVerificationItem]:
    """Список всех работ группы со статусом SUBMITTED, ожидающих верификации старостой («Зачтено»)."""
    rows = db.execute(
        select(StudentTask, Task, Subject, User)
        .join(Task, StudentTask.task_id == Task.id)
        .join(Subject, Task.subject_id == Subject.id)
        .join(User, StudentTask.student_id == User.id)
        .where(
            Subject.group_id == starosta.group_id,
            StudentTask.status == "SUBMITTED",
        )
        .order_by(StudentTask.submitted_at.asc())
    ).all()

    return [
        PendingVerificationItem(
            student_task_id=st.id,
            task_id=task.id,
            task_title=task.title,
            subject_short_name=subj.short_name,
            student_id=user.id,
            student_full_name=user.full_name,
            roster_number=user.roster_number,
            variant_number=st.variant_number,
            submission_url=st.submission_url,
            submitted_at=as_aware(st.submitted_at) if st.submitted_at else None,
            max_score=task.max_score,
        )
        for st, task, subj, user in rows
    ]


def verify_student_task(
    db: Session,
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    starosta: User,
    status_value: str,
    score: Decimal | None = None,
    comment: str | None = None,
) -> StudentTask:
    """Этап 2: Староста подтверждает («Зачтено» = VERIFIED) или отклоняет (REJECTED) работу."""
    if status_value not in ("VERIFIED", "REJECTED"):
        raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_STATUS", "Статус должен быть VERIFIED или REJECTED")

    task = get_task_or_404(db, task_id, starosta.group_id)
    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task.id,
            StudentTask.student_id == student_id,
        )
    )
    if st is None:
        raise _error(status.HTTP_404_NOT_FOUND, "STUDENT_TASK_NOT_FOUND", "Работа студента не найдена")

    if score is not None and task.max_score is not None and score > task.max_score:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "SCORE_EXCEEDS_MAX",
            f"Оценка {score} превышает максимальный балл {task.max_score}",
        )

    st.status = status_value
    st.score = score
    st.verification_comment = comment.strip() if comment else None
    st.verified_by = starosta.id
    st.verified_at = utcnow()
    st.updated_at = utcnow()

    if status_value == "VERIFIED":
        score_text = f" (оценка: {score})" if score is not None else ""
        create_notification(
            db,
            recipient_id=student_id,
            notification_type="TASK_VERIFIED",
            title=f"Зачтено: {task.title}",
            body=f"Староста подтвердил выполнение работы{score_text}."
            + (f" Комментарий: {st.verification_comment}" if st.verification_comment else ""),
            related_task_id=task.id,
        )
    else:
        create_notification(
            db,
            recipient_id=student_id,
            notification_type="TASK_REJECTED",
            title=f"На доработку: {task.title}",
            body="Староста вернул работу на доработку."
            + (f" Причина: {st.verification_comment}" if st.verification_comment else ""),
            related_task_id=task.id,
        )

    write_audit(
        db,
        action="TASK_VERIFIED" if status_value == "VERIFIED" else "TASK_REJECTED",
        entity_type="student_task",
        entity_id=st.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"status": status_value, "score": str(score) if score else None},
    )
    db.commit()
    db.refresh(st)
    return st


# =============================================================================
# 6. РУЧНОЕ ПЕРЕНАЗНАЧЕНИЕ ВАРИАНТА (Карточка 3)
# =============================================================================

def reassign_student_variant(
    db: Session,
    task_id: uuid.UUID,
    student_id: uuid.UUID,
    variant_number: int,
    starosta: User,
    lock_variant: bool = True,
) -> StudentTask:
    """Ручная смена варианта студенту старостой с фиксацией (variant_locked=True)."""
    task = get_task_or_404(db, task_id, starosta.group_id)
    if variant_number < 1 or variant_number > task.variants_count:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "INVALID_VARIANT",
            f"Номер варианта должен быть в диапазоне от 1 до {task.variants_count}",
        )

    st = db.scalar(
        select(StudentTask).where(
            StudentTask.task_id == task.id,
            StudentTask.student_id == student_id,
        )
    )
    if st is None:
        st = StudentTask(
            task_id=task.id,
            student_id=student_id,
            variant_number=variant_number,
            variant_locked=lock_variant,
            status="NOT_STARTED",
        )
        db.add(st)
    else:
        st.variant_number = variant_number
        st.variant_locked = lock_variant
        st.updated_at = utcnow()

    write_audit(
        db,
        action="VARIANT_REASSIGNED",
        entity_type="student_task",
        entity_id=st.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"student_id": str(student_id), "variant_number": variant_number, "locked": lock_variant},
    )
    db.commit()
    db.refresh(st)
    return st


# =============================================================================
# 7. СООБЩЕНИЯ ОБ ОШИБКАХ В ЗАДАНИИ (п. 4.2.7 ТЗ)
# =============================================================================

def create_task_error_report(
    db: Session,
    task_id: uuid.UUID,
    reporter: User,
    message: str,
) -> TaskErrorReportOut:
    """Студент сообщает об ошибке/опечатке в задании. Старосте уходит уведомление."""
    task = get_task_or_404(db, task_id, reporter.group_id)
    report = TaskErrorReport(
        task_id=task.id,
        reporter_id=reporter.id,
        message=message.strip(),
        status="OPEN",
    )
    db.add(report)
    db.flush()

    starostas = list(
        db.scalars(
            select(User).where(
                User.group_id == reporter.group_id,
                User.role == "STAROSTA",
                User.membership_status == "ACTIVE",
            )
        ).all()
    )
    for starosta in starostas:
        if starosta.id != reporter.id:
            create_notification(
                db,
                recipient_id=starosta.id,
                notification_type="TASK_ERROR_REPORT",
                title=f"Сообщение об ошибке: {task.title}",
                body=f"{reporter.full_name}: {report.message[:160]}",
                related_task_id=task.id,
            )

    write_audit(
        db,
        action="TASK_ERROR_REPORTED",
        entity_type="task_error_report",
        entity_id=report.id,
        actor_id=reporter.id,
        group_id=reporter.group_id,
        new_values={"task_id": str(task.id), "message": report.message[:200]},
    )
    db.commit()
    db.refresh(report)

    out = TaskErrorReportOut.model_validate(report)
    out.task_title = task.title
    out.reporter_name = reporter.full_name
    return out


def list_task_error_reports(
    db: Session,
    starosta: User,
    *,
    status_filter: str | None = None,
) -> list[TaskErrorReportOut]:
    """Список сообщений об ошибках в заданиях группы для старосты."""
    query = (
        select(TaskErrorReport, Task.title, User.full_name)
        .join(Task, TaskErrorReport.task_id == Task.id)
        .join(Subject, Task.subject_id == Subject.id)
        .join(User, TaskErrorReport.reporter_id == User.id)
        .where(Subject.group_id == starosta.group_id)
    )
    if status_filter:
        query = query.where(TaskErrorReport.status == status_filter.upper())
    query = query.order_by(TaskErrorReport.created_at.desc())

    rows = db.execute(query).all()
    result: list[TaskErrorReportOut] = []
    for rep, task_title, reporter_name in rows:
        out = TaskErrorReportOut.model_validate(rep)
        out.task_title = task_title
        out.reporter_name = reporter_name
        result.append(out)
    return result


def resolve_task_error_report(
    db: Session,
    report_id: uuid.UUID,
    starosta: User,
    resolution_comment: str | None = None,
) -> TaskErrorReportOut:
    """Староста помечает сообщение об ошибке решённым и уведомляет автора."""
    rep = db.get(TaskErrorReport, report_id)
    if rep is None:
        raise _error(status.HTTP_404_NOT_FOUND, "REPORT_NOT_FOUND", "Сообщение об ошибке не найдено")

    task = get_task_or_404(db, rep.task_id, starosta.group_id)
    rep.status = "RESOLVED"
    rep.resolved_by = starosta.id
    rep.resolution_comment = resolution_comment.strip() if resolution_comment else None
    rep.resolved_at = utcnow()

    if rep.reporter_id != starosta.id:
        create_notification(
            db,
            recipient_id=rep.reporter_id,
            notification_type="TASK_ERROR_RESOLVED",
            title=f"Ошибка в задании исправлена: {task.title}",
            body=rep.resolution_comment or "Староста рассмотрел ваше сообщение об ошибке.",
            related_task_id=task.id,
        )

    write_audit(
        db,
        action="TASK_ERROR_RESOLVED",
        entity_type="task_error_report",
        entity_id=rep.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"resolution_comment": rep.resolution_comment},
    )
    db.commit()
    db.refresh(rep)

    reporter = db.get(User, rep.reporter_id)
    out = TaskErrorReportOut.model_validate(rep)
    out.task_title = task.title
    out.reporter_name = reporter.full_name if reporter else None
    return out
