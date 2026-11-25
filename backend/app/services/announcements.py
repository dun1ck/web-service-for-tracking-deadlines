"""Сервисный слой для модуля «Объявления старосты» (Announcement, п. 4.5.8, 4.6.8 ТЗ)."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.timeutils import as_aware, utcnow
from app.models import Announcement, AnnouncementRead, Subgroup, Subject, User
from app.schemas.announcements import AnnouncementCreate, AnnouncementOut, AnnouncementUpdate
from app.services.audit import write_audit
from app.services.notifications import notify_group_members


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _validate_relations(
    db: Session,
    group_id: uuid.UUID,
    subject_id: uuid.UUID | None,
    target_subgroup_id: uuid.UUID | None,
) -> None:
    if subject_id is not None:
        subj = db.get(Subject, subject_id)
        if subj is None or subj.group_id != group_id:
            raise _error(status.HTTP_404_NOT_FOUND, "SUBJECT_NOT_FOUND", "Дисциплина не найдена в вашей группе")
    if target_subgroup_id is not None:
        sg = db.get(Subgroup, target_subgroup_id)
        if sg is None or sg.group_id != group_id:
            raise _error(status.HTTP_404_NOT_FOUND, "SUBGROUP_NOT_FOUND", "Подгруппа не найдена в вашей группе")


def create_announcement(db: Session, starosta: User, data: AnnouncementCreate) -> Announcement:
    """Создаёт объявление старосты и рассылает уведомления в «колокольчик»."""
    if starosta.group_id is None:
        raise _error(status.HTTP_400_BAD_REQUEST, "NO_GROUP", "Пользователь не привязан к группе")

    _validate_relations(db, starosta.group_id, data.subject_id, data.target_subgroup_id)

    ann = Announcement(
        group_id=starosta.group_id,
        subject_id=data.subject_id,
        target_subgroup_id=data.target_subgroup_id,
        author_id=starosta.id,
        title=data.title.strip(),
        content=data.content.strip(),
        is_important=data.is_important,
        is_pinned=data.is_pinned,
        expires_at=as_aware(data.expires_at) if data.expires_at else None,
        is_archived=False,
    )
    db.add(ann)
    db.flush()

    prefix = "Важное объявление: " if ann.is_important else "Новое объявление: "
    notify_group_members(
        db,
        group_id=starosta.group_id,
        subgroup_id=ann.target_subgroup_id,
        exclude_user_id=starosta.id,
        notification_type="ANNOUNCEMENT_NEW",
        title=f"{prefix}{ann.title}",
        body=ann.content[:180],
        related_announcement_id=ann.id,
    )

    write_audit(
        db,
        action="ANNOUNCEMENT_CREATED",
        entity_type="announcement",
        entity_id=ann.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values={"title": ann.title, "is_important": ann.is_important, "is_pinned": ann.is_pinned},
    )
    db.commit()
    db.refresh(ann)
    return ann


def list_announcements(
    db: Session,
    user: User,
    *,
    is_archived: bool | None = False,
    pinned_only: bool = False,
) -> list[AnnouncementOut]:
    """Возвращает ленту объявлений группы с фильтрацией по подгруппе и отметкой «Прочитано»."""
    query = select(Announcement).where(Announcement.group_id == user.group_id)

    if is_archived is not None:
        query = query.where(Announcement.is_archived == is_archived)
    if pinned_only:
        query = query.where(Announcement.is_pinned.is_(True))

    # Студенты видят общие объявления и объявления своей подгруппы
    if user.role != "STAROSTA":
        if user.subgroup_id is not None:
            query = query.where(
                or_(
                    Announcement.target_subgroup_id.is_(None),
                    Announcement.target_subgroup_id == user.subgroup_id,
                )
            )
        else:
            query = query.where(Announcement.target_subgroup_id.is_(None))

    query = query.order_by(Announcement.is_pinned.desc(), Announcement.created_at.desc())
    anns = list(db.scalars(query).all())
    if not anns:
        return []

    ann_ids = [a.id for a in anns]

    # Какие объявления прочитал текущий пользователь
    read_ids = set(
        db.scalars(
            select(AnnouncementRead.announcement_id).where(
                AnnouncementRead.announcement_id.in_(ann_ids),
                AnnouncementRead.user_id == user.id,
            )
        ).all()
    )

    # Общее количество прочтений на каждое объявление
    counts_rows = db.execute(
        select(AnnouncementRead.announcement_id, func.count(AnnouncementRead.id))
        .where(AnnouncementRead.announcement_id.in_(ann_ids))
        .group_by(AnnouncementRead.announcement_id)
    ).all()
    read_counts = {row[0]: row[1] for row in counts_rows}

    # Справочники предметов, подгрупп и авторов
    subj_map = {
        s.id: s.short_name
        for s in db.scalars(select(Subject).where(Subject.group_id == user.group_id)).all()
    }
    sg_map = {
        sg.id: sg.subgroup_number
        for sg in db.scalars(select(Subgroup).where(Subgroup.group_id == user.group_id)).all()
    }
    authors_map = {
        u.id: u.full_name
        for u in db.scalars(select(User).where(User.group_id == user.group_id)).all()
    }

    result = []
    for a in anns:
        result.append(
            AnnouncementOut(
                id=a.id,
                group_id=a.group_id,
                subject_id=a.subject_id,
                subject_short_name=subj_map.get(a.subject_id) if a.subject_id else None,
                target_subgroup_id=a.target_subgroup_id,
                target_subgroup_number=sg_map.get(a.target_subgroup_id) if a.target_subgroup_id else None,
                author_id=a.author_id,
                author_name=authors_map.get(a.author_id),
                title=a.title,
                content=a.content,
                is_important=a.is_important,
                is_pinned=a.is_pinned,
                expires_at=as_aware(a.expires_at) if a.expires_at else None,
                is_archived=a.is_archived,
                created_at=as_aware(a.created_at),
                updated_at=as_aware(a.updated_at),
                is_read=a.id in read_ids,
                read_count=read_counts.get(a.id, 0),
            )
        )
    return result


def get_announcement_or_404(db: Session, announcement_id: uuid.UUID, group_id: uuid.UUID) -> Announcement:
    ann = db.get(Announcement, announcement_id)
    if ann is None or ann.group_id != group_id:
        raise _error(status.HTTP_404_NOT_FOUND, "ANNOUNCEMENT_NOT_FOUND", "Объявление не найдено")
    return ann


def update_announcement(
    db: Session,
    announcement_id: uuid.UUID,
    starosta: User,
    data: AnnouncementUpdate,
) -> Announcement:
    ann = get_announcement_or_404(db, announcement_id, starosta.group_id)
    update_dict = data.model_dump(exclude_unset=True)

    _validate_relations(
        db,
        starosta.group_id,
        update_dict.get("subject_id", ann.subject_id),
        update_dict.get("target_subgroup_id", ann.target_subgroup_id),
    )

    for field, val in update_dict.items():
        if field == "expires_at" and val is not None:
            val = as_aware(val)
        elif isinstance(val, str):
            val = val.strip()
        setattr(ann, field, val)

    ann.updated_at = utcnow()
    write_audit(
        db,
        action="ANNOUNCEMENT_UPDATED",
        entity_type="announcement",
        entity_id=ann.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
        new_values=update_dict,
    )
    db.commit()
    db.refresh(ann)
    return ann


def mark_announcement_read(db: Session, announcement_id: uuid.UUID, user: User) -> dict:
    """Фиксирует отметку ознакомления пользователя с объявлением."""
    ann = get_announcement_or_404(db, announcement_id, user.group_id)
    exists = db.scalar(
        select(AnnouncementRead.id).where(
            AnnouncementRead.announcement_id == ann.id,
            AnnouncementRead.user_id == user.id,
        )
    )
    if exists is None:
        db.add(AnnouncementRead(announcement_id=ann.id, user_id=user.id))
        db.commit()
    return {"message": "Объявление отмечено прочитанным", "announcement_id": str(ann.id)}


def delete_announcement(db: Session, announcement_id: uuid.UUID, starosta: User) -> dict:
    ann = get_announcement_or_404(db, announcement_id, starosta.group_id)
    db.delete(ann)
    write_audit(
        db,
        action="ANNOUNCEMENT_DELETED",
        entity_type="announcement",
        entity_id=ann.id,
        actor_id=starosta.id,
        group_id=starosta.group_id,
    )
    db.commit()
    return {"message": "Объявление удалено"}
