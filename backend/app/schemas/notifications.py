"""Pydantic-схемы для внутрисистемных уведомлений («колокольчик», п. 4.10 ТЗ)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    recipient_id: uuid.UUID
    related_task_id: uuid.UUID | None = None
    related_announcement_id: uuid.UUID | None = None
    notification_type: str
    title: str
    body: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationFeedOut(BaseModel):
    unread_count: int
    items: list[NotificationOut]
