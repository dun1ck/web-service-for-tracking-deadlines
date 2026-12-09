"""REST API эндпоинты центра внутрисистемных уведомлений («колокольчик», п. 4.10 ТЗ)."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_active_member
from app.core.database import get_db
from app.models import User
from app.schemas.notifications import NotificationFeedOut, NotificationOut
from app.services.notifications import (
    get_notifications_feed,
    mark_all_notifications_read,
    mark_notification_read,
    sync_deadline_reminders,
)

router = APIRouter(prefix="/notifications", tags=["Объявления и Уведомления"])


@router.get(
    "",
    response_model=NotificationFeedOut,
    summary="Лента уведомлений и счётчик непрочитанных",
)
def list_my_notifications(
    unread_only: bool = Query(default=False, description="Только непрочитанные"),
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> NotificationFeedOut:
    sync_deadline_reminders(db, user)
    return get_notifications_feed(db, user.id, unread_only=unread_only, limit=limit)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationOut,
    summary="Отметить уведомление прочитанным",
)
def read_single_notification(
    notification_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> NotificationOut:
    notif = mark_notification_read(db, notification_id, user.id)
    return NotificationOut.model_validate(notif)


@router.post(
    "/read-all",
    summary="Отметить все уведомления прочитанными",
)
def read_all_notifications(
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    updated = mark_all_notifications_read(db, user.id)
    return {"message": "Все уведомления отмечены прочитанными", "updated_count": updated}
