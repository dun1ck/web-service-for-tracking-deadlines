"""REST API эндпоинт Главного дашборда (навигация в 2–3 клика, п. 4.3.1, 4.6.1 ТЗ)."""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ROLE_STAROSTA, get_active_member
from app.core.database import get_db
from app.core.timeutils import utcnow
from app.models import Notification, StudentTask, Subject, Task, User
from app.schemas.dashboard import DashboardOut, DashboardStats
from app.services.announcements import list_announcements
from app.services.tasks import list_tasks

router = APIRouter(prefix="/dashboard", tags=["Система и Мониторинг"])


@router.get(
    "",
    response_model=DashboardOut,
    summary="Агрегированная сводка Главного дашборда",
)
def get_dashboard(
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> DashboardOut:
    """Возвращает горящие дедлайны, прогресс «Зачтено», закреплённые объявления и счётчик уведомлений."""
    tasks = list_tasks(db, current_user=user, is_archived=False)
    now = utcnow()
    in_24h = now + timedelta(hours=24)
    in_7d = now + timedelta(days=7)

    urgent_count = 0
    upcoming_7d_count = 0
    overdue_count = 0
    verified_count = 0
    submitted_pending_count = 0

    for t in tasks:
        my_status = t.my_task.status if t.my_task else None
        is_done = my_status == "VERIFIED"
        if is_done:
            verified_count += 1
        elif my_status == "SUBMITTED":
            submitted_pending_count += 1

        dl = t.effective_deadline or t.common_deadline
        if not is_done:
            if dl < now:
                overdue_count += 1
            elif dl <= in_24h:
                urgent_count += 1
            if now <= dl <= in_7d:
                upcoming_7d_count += 1

    # Для старосты — количество работ, ожидающих верификации, и заявок на вступление
    pending_verification_count = 0
    pending_members_count = 0
    if user.role == ROLE_STAROSTA:
        pending_verification_count = (
            db.scalar(
                select(func.count(StudentTask.id))
                .join(Task, StudentTask.task_id == Task.id)
                .join(Subject, Task.subject_id == Subject.id)
                .where(
                    Subject.group_id == user.group_id,
                    StudentTask.status == "SUBMITTED",
                )
            )
            or 0
        )
        pending_members_count = (
            db.scalar(
                select(func.count(User.id)).where(
                    User.group_id == user.group_id,
                    User.membership_status == "PENDING",
                )
            )
            or 0
        )

    unread_notifications_count = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_id == user.id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )

    pinned_announcements = list_announcements(db, user, is_archived=False, pinned_only=True)
    # Если закреплённых нет, покажем 2 последних важных/актуальных объявления
    if not pinned_announcements:
        pinned_announcements = list_announcements(db, user, is_archived=False)[:2]

    # Сортируем ближайшие задания по effective_deadline (сначала актуальные, в пределах 6 штук)
    sorted_tasks = sorted(
        tasks,
        key=lambda item: (
            1 if (item.my_task and item.my_task.status == "VERIFIED") else 0,
            item.effective_deadline or item.common_deadline,
        ),
    )

    return DashboardOut(
        stats=DashboardStats(
            urgent_count=urgent_count,
            upcoming_7d_count=upcoming_7d_count,
            overdue_count=overdue_count,
            verified_count=verified_count,
            total_tasks_count=len(tasks),
            submitted_pending_count=submitted_pending_count,
            pending_verification_count=pending_verification_count,
            pending_members_count=pending_members_count,
            unread_notifications_count=unread_notifications_count,
        ),
        upcoming_tasks=sorted_tasks[:6],
        pinned_announcements=pinned_announcements,
    )
