"""Pydantic-схемы для Главного дашборда (п. 4.3.1, 4.6.1 ТЗ)."""

from pydantic import BaseModel

from app.schemas.announcements import AnnouncementOut
from app.schemas.tasks import TaskOut


class DashboardStats(BaseModel):
    urgent_count: int = 0
    upcoming_7d_count: int = 0
    overdue_count: int = 0
    verified_count: int = 0
    total_tasks_count: int = 0
    submitted_pending_count: int = 0
    pending_verification_count: int = 0
    pending_members_count: int = 0
    unread_notifications_count: int = 0


class DashboardOut(BaseModel):
    stats: DashboardStats
    upcoming_tasks: list[TaskOut]
    pinned_announcements: list[AnnouncementOut]
