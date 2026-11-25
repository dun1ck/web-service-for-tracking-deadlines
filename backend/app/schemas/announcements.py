"""Pydantic-схемы для модуля «Объявления старосты» (Announcement, п. 4.5.8, 4.6.8 ТЗ)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200, description="Заголовок объявления")
    content: str = Field(..., min_length=2, description="Текст объявления")
    subject_id: uuid.UUID | None = Field(default=None, description="Привязка к дисциплине (необязательно)")
    target_subgroup_id: uuid.UUID | None = Field(default=None, description="Для конкретной подгруппы (null = вся группа)")
    is_important: bool = Field(default=False, description="Пометить как важное (рассылка уведомлений)")
    is_pinned: bool = Field(default=False, description="Закрепить на Главном дашборде")
    expires_at: datetime | None = Field(default=None, description="Срок актуальности (необязательно)")


class AnnouncementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    content: str | None = Field(default=None, min_length=2)
    subject_id: uuid.UUID | None = None
    target_subgroup_id: uuid.UUID | None = None
    is_important: bool | None = None
    is_pinned: bool | None = None
    expires_at: datetime | None = None
    is_archived: bool | None = None


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    group_id: uuid.UUID
    subject_id: uuid.UUID | None = None
    subject_short_name: str | None = None
    target_subgroup_id: uuid.UUID | None = None
    target_subgroup_number: int | None = None
    author_id: uuid.UUID
    author_name: str | None = None
    title: str
    content: str
    is_important: bool
    is_pinned: bool
    expires_at: datetime | None = None
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    is_read: bool = False
    read_count: int = 0
