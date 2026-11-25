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
