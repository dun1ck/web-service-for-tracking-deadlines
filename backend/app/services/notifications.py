"""Сервисный слой для внутрисистемных уведомлений («колокольчик», п. 4.10 ТЗ)."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.timeutils import utcnow
from app.models import Notification, User
from app.schemas.notifications import NotificationFeedOut, NotificationOut


def create_notification(
    db: Session,
    *,
    recipient_id: uuid.UUID,
    notification_type: str,
    title: str,
    body: str,
    related_task_id: uuid.UUID | None = None,
    related_announcement_id: uuid.UUID | None = None,
) -> Notification:
    """Создаёт уведомление в сессии БД (коммит выполняется вызывающей стороной)."""
    notif = Notification(
        recipient_id=recipient_id,
        related_task_id=related_task_id,
        related_announcement_id=related_announcement_id,
        notification_type=notification_type,
        title=title[:200],
        body=body,
        is_read=False,
    )
    db.add(notif)
    return notif


def notify_group_members(
    db: Session,
    *,
    group_id: uuid.UUID,
    notification_type: str,
    title: str,
    body: str,
    subgroup_id: uuid.UUID | None = None,
    exclude_user_id: uuid.UUID | None = None,
    related_task_id: uuid.UUID | None = None,
    related_announcement_id: uuid.UUID | None = None,
) -> int:
    """Рассылает внутрисистемные уведомления активным участникам группы (или подгруппы)."""
    query = select(User.id).where(
        User.group_id == group_id,
        User.membership_status == "ACTIVE",
    )
    if subgroup_id is not None:
        query = query.where(User.subgroup_id == subgroup_id)
    if exclude_user_id is not None:
        query = query.where(User.id != exclude_user_id)

    recipient_ids = list(db.scalars(query).all())
    for uid in recipient_ids:
        create_notification(
            db,
            recipient_id=uid,
            notification_type=notification_type,
            title=title,
            body=body,
            related_task_id=related_task_id,
            related_announcement_id=related_announcement_id,
        )
    return len(recipient_ids)


def get_notifications_feed(
    db: Session,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
    limit: int = 30,
) -> NotificationFeedOut:
    """Возвращает ленту уведомлений и количество непрочитанных для «колокольчика»."""
    unread_count = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.recipient_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )

    query = select(Notification).where(Notification.recipient_id == user_id)
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    query = query.order_by(Notification.created_at.desc()).limit(limit)

    rows = list(db.scalars(query).all())
    return NotificationFeedOut(
        unread_count=unread_count,
        items=[NotificationOut.model_validate(r) for r in rows],
    )


def mark_notification_read(db: Session, notification_id: uuid.UUID, user_id: uuid.UUID) -> Notification:
    """Отмечает конкретное уведомление прочитанным."""
    notif = db.get(Notification, notification_id)
    if notif is None or notif.recipient_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOTIFICATION_NOT_FOUND", "message": "Уведомление не найдено"},
        )
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = utcnow()
        db.commit()
        db.refresh(notif)
    return notif


def mark_all_notifications_read(db: Session, user_id: uuid.UUID) -> int:
    """Отмечает все непрочитанные уведомления пользователя прочитанными."""
    res = db.execute(
        update(Notification)
        .where(Notification.recipient_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=utcnow())
    )
    db.commit()
    return res.rowcount or 0


def sync_deadline_reminders(db: Session, user: User) -> int:
    """Идемпотентно генерирует напоминания о дедлайнах за 3 дня, 24 часа и 2 часа (п. 4.10 ТЗ)."""
    if user.group_id is None:
        return 0

    from app.services.tasks import list_tasks

    tasks = list_tasks(db, current_user=user, is_archived=False)
    now = utcnow()

    # Уже существующие напоминания пользователя по (related_task_id, notification_type)
    existing_pairs = set(
        db.execute(
            select(Notification.related_task_id, Notification.notification_type).where(
                Notification.recipient_id == user.id,
                Notification.notification_type.in_(("DEADLINE_2H", "DEADLINE_24H", "DEADLINE_3D")),
            )
        ).all()
    )

    created = 0
    for t in tasks:
        if t.my_task and t.my_task.status == "VERIFIED":
            continue
        dl = t.effective_deadline or t.common_deadline
        hours_left = (dl - now).total_seconds() / 3600.0
        if hours_left <= 0:
            continue

        if hours_left <= 2:
            ntype, title = "DEADLINE_2H", f"Осталось менее 2 часов: {t.title}"
            body = f"Срочно! Срок сдачи по предмету {t.subject_short_name or ''} истекает менее чем через 2 часа."
        elif hours_left <= 24:
            ntype, title = "DEADLINE_24H", f"Осталось менее 24 часов: {t.title}"
            body = f"Горящий дедлайн по предмету {t.subject_short_name or ''}: до сдачи меньше суток."
        elif hours_left <= 72:
            ntype, title = "DEADLINE_3D", f"Напоминание (3 дня): {t.title}"
            body = f"До сдачи работы по предмету {t.subject_short_name or ''} осталось менее 3 дней."
        else:
            continue

        if (t.id, ntype) not in existing_pairs:
            create_notification(
                db,
                recipient_id=user.id,
                notification_type=ntype,
                title=title,
                body=body,
                related_task_id=t.id,
            )
            existing_pairs.add((t.id, ntype))
            created += 1

    if created > 0:
        db.commit()
    return created
