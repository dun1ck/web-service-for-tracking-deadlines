"""REST API эндпоинты для модуля «Объявления старосты» (Announcement, п. 4.5.8, 4.6.8 ТЗ)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_active_member, require_starosta
from app.core.database import get_db
from app.models import User
from app.schemas.announcements import AnnouncementCreate, AnnouncementOut, AnnouncementUpdate
from app.services.announcements import (
    create_announcement,
    delete_announcement,
    list_announcements,
    mark_announcement_read,
    update_announcement,
)

router = APIRouter(prefix="/announcements", tags=["Объявления и Уведомления"])


@router.post(
    "",
    response_model=AnnouncementOut,
    status_code=status.HTTP_201_CREATED,
    summary="Создать объявление (только староста)",
)
def create_new_announcement(
    payload: AnnouncementCreate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> AnnouncementOut:
    ann = create_announcement(db, starosta, payload)
    out = AnnouncementOut.model_validate(ann)
    out.author_name = starosta.full_name
    return out


@router.get(
    "",
    response_model=list[AnnouncementOut],
    summary="Лента объявлений группы (с фильтрацией по подгруппе и архиву)",
)
def get_announcements_list(
    is_archived: bool | None = Query(default=False, description="Показать архивные"),
    pinned_only: bool = Query(default=False, description="Только закреплённые"),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> list[AnnouncementOut]:
    return list_announcements(db, user, is_archived=is_archived, pinned_only=pinned_only)


@router.patch(
    "/{announcement_id}",
    response_model=AnnouncementOut,
    summary="Редактировать, закрепить или архивировать объявление (только староста)",
)
def update_existing_announcement(
    announcement_id: uuid.UUID,
    payload: AnnouncementUpdate,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> AnnouncementOut:
    ann = update_announcement(db, announcement_id, starosta, payload)
    out = AnnouncementOut.model_validate(ann)
    out.author_name = starosta.full_name
    return out


@router.post(
    "/{announcement_id}/read",
    summary="Отметить объявление прочитанным («Ознакомлен»)",
)
def mark_read_endpoint(
    announcement_id: uuid.UUID,
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> dict:
    return mark_announcement_read(db, announcement_id, user)


@router.delete(
    "/{announcement_id}",
    summary="Удалить объявление (только староста)",
)
def remove_announcement(
    announcement_id: uuid.UUID,
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> dict:
    return delete_announcement(db, announcement_id, starosta)
